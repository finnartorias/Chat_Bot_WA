from concurrent.futures import ThreadPoolExecutor
import logging
import os
import threading
import time
from typing import Any

from neonize.client import NewClient
from neonize.events import ConnectedEv, DisconnectedEv, MessageEv
from neonize.utils.enum import ChatPresence, ChatPresenceMedia
from neonize.utils.jid import Jid2String, build_jid
from neonize.utils.message import extract_text
import segno

from ai_service import GeminiChatService
from config import get_settings, normalize_phone_digits
from database import DenkesDatabase
from whatsapp_service import (
    IncomingWAMessage,
    MessageRateLimiter,
    OutboundReplyThrottle,
    compute_human_typing_delay,
    handle_incoming_wa_message,
    qr_bytes_to_svg_data_uri,
    should_handle_wa_message,
    write_wa_status,
)

logging.basicConfig(level=logging.WARNING)
logger = logging.getLogger(__name__)

_NOISY_LOGGERS = (
    "whatsmeow",
    "whatsmeow.Client",
    "whatsmeow.Client.Socket",
    "neonize",
    "neonize.utils.ffmpeg",
    "httpx",
    "httpx2",
    "httpcore",
    "google_genai",
    "google.genai",
    "uvicorn.access",
)


def _configure_quiet_logging() -> None:
    """Suppress noisy third-party INFO/WARNING logs in the terminal."""
    for name in _NOISY_LOGGERS:
        logging.getLogger(name).setLevel(logging.ERROR)


_configure_quiet_logging()

_WORKER_POOL = ThreadPoolExecutor(max_workers=8, thread_name_prefix="wa-bot")

_LID_PN_CACHE: dict[str, Any] = {}
_LID_PN_CACHE_LOCK = threading.Lock()
_LID_PN_CACHE_MAX_SIZE = 1000


def clear_lid_cache() -> None:
    """Clear the cached LID-to-phone JID mapping."""
    with _LID_PN_CACHE_LOCK:
        _LID_PN_CACHE.clear()


def _cache_lid_pn(lid_key: str, pn_jid: Any) -> None:
    if not lid_key:
        return
    with _LID_PN_CACHE_LOCK:
        if len(_LID_PN_CACHE) >= _LID_PN_CACHE_MAX_SIZE:
            _LID_PN_CACHE.clear()
        _LID_PN_CACHE[lid_key] = pn_jid


def resolve_sender_jid(source: Any, wa_client: Any = None) -> Any:
    """Resolve the sender's phone JID, handling WhatsApp @lid via SenderAlt, cache, store, or Chat."""
    chat_jid = source.Chat
    sender_jid = (
        source.Sender
        if getattr(source, "Sender", None) and not source.Sender.IsEmpty
        else chat_jid
    )
    if getattr(sender_jid, "Server", "") == "lid":
        lid_key = str(getattr(sender_jid, "User", "") or "")
        sender_alt = getattr(source, "SenderAlt", None)
        if (
            sender_alt is not None
            and not sender_alt.IsEmpty
            and getattr(sender_alt, "Server", "") != "lid"
        ):
            _cache_lid_pn(lid_key, sender_alt)
            return sender_alt
        if lid_key:
            with _LID_PN_CACHE_LOCK:
                cached_pn = _LID_PN_CACHE.get(lid_key)
            if cached_pn is not None:
                return cached_pn
        if wa_client is not None:
            try:
                pn_jid = wa_client.get_pn_from_lid(sender_jid)
                if (
                    pn_jid is not None
                    and not getattr(pn_jid, "IsEmpty", False)
                    and getattr(pn_jid, "Server", "") != "lid"
                ):
                    _cache_lid_pn(lid_key, pn_jid)
                    return pn_jid
            except Exception:
                logger.debug("Gagal resolve phone JID dari LID.", exc_info=True)
        if (
            not getattr(source, "IsGroup", False)
            and chat_jid is not None
            and getattr(chat_jid, "Server", "") != "lid"
        ):
            return chat_jid
    return sender_jid


def _send_presence_safe(
    wa_client: NewClient,
    chat_jid: object,
    state: ChatPresence,
) -> None:
    try:
        wa_client.send_chat_presence(
            chat_jid,
            state,
            ChatPresenceMedia.CHAT_PRESENCE_MEDIA_TEXT,
        )
    except Exception:
        logger.debug("Gagal mengirim status typing WhatsApp.", exc_info=True)


def build_whatsapp_client(
    db: DenkesDatabase | None = None,
    ai_service: GeminiChatService | None = None,
) -> NewClient:
    """Create and configure the neonize WhatsApp client for Denkes."""
    _configure_quiet_logging()
    settings = get_settings()
    if db is None:
        db = DenkesDatabase(settings.denkes_db_path)
        db.init_db(seed=True)
    if ai_service is None:
        ai_service = GeminiChatService(db=db)
    limiter = MessageRateLimiter(
        max_message_age_seconds=settings.wa_max_message_age_seconds,
        cooldown_seconds=settings.wa_cooldown_seconds,
        max_messages_per_minute=settings.wa_max_messages_per_minute,
    )
    reply_throttle = OutboundReplyThrottle(
        min_interval_seconds=settings.wa_reply_delay_seconds,
        jitter_seconds=settings.wa_reply_jitter_seconds,
    )
    effective_allowed: set[str] = set(settings.wa_allowed_numbers)
    allowed_lock = threading.Lock()

    def _get_allowed_numbers() -> tuple[str, ...]:
        if not settings.wa_allowed_numbers:
            return ()
        with allowed_lock:
            return tuple(effective_allowed)

    session_dir = os.path.dirname(settings.wa_session_db)
    if session_dir:
        os.makedirs(session_dir, exist_ok=True)
    client = NewClient(settings.wa_session_db)

    @client.event.qr
    def on_qr(_: NewClient, qr_data: bytes) -> None:
        try:
            qr_uri = qr_bytes_to_svg_data_uri(qr_data)
            write_wa_status("qr", qr_data_uri=qr_uri)
            print(
                f"\n[WhatsApp] QR Code siap! Scan di terminal di bawah "
                f"atau buka http://localhost:{settings.port}/denkes"
            )
            segno.make_qr(qr_data).terminal(compact=True)
        except Exception:
            logger.exception("Gagal memproses QR Code WhatsApp.")

    @client.event(ConnectedEv)
    def on_connected(wa_client: NewClient, __: ConnectedEv) -> None:
        write_wa_status("connected", qr_data_uri="")
        if settings.wa_allowed_numbers:
            for num in settings.wa_allowed_numbers:
                try:
                    lid_jid = wa_client.get_lid_from_pn(build_jid(num, "s.whatsapp.net"))
                    if lid_jid is not None and getattr(lid_jid, "User", ""):
                        lid_digits = normalize_phone_digits(str(lid_jid.User))
                        if lid_digits:
                            with allowed_lock:
                                effective_allowed.add(lid_digits)
                except Exception:
                    logger.debug("Gagal pre-resolve LID untuk %s.", num, exc_info=True)
        print("\n[WhatsApp] Bot Denkes terhubung ke WhatsApp dan siap menerima pesan!")

    @client.event(DisconnectedEv)
    def on_disconnected(_: NewClient, __: DisconnectedEv) -> None:
        write_wa_status("disconnected", qr_data_uri="")
        logger.warning("Koneksi WhatsApp terputus.")

    def _reply_throttled(
        wa_client: NewClient,
        text: str,
        message: MessageEv,
        chat_jid: object,
        is_group: bool,
    ) -> None:
        reply_throttle.wait()
        if is_group:
            wa_client.reply_message(text, message)
        else:
            wa_client.send_message(chat_jid, text)

    def _process_and_reply(
        wa_client: NewClient,
        message: MessageEv,
        chat_jid: object,
        incoming: IncomingWAMessage,
        allowed_numbers: tuple[str, ...],
    ) -> None:
        print(f"[WA Masuk] {incoming.sender_id}: {incoming.text}")
        typing_started_at = time.monotonic()
        _send_presence_safe(wa_client, chat_jid, ChatPresence.CHAT_PRESENCE_COMPOSING)
        try:
            reply = handle_incoming_wa_message(
                incoming,
                ai_service=ai_service,
                group_trigger=settings.wa_group_trigger,
                safe_mode=settings.wa_safe_mode,
                allowed_numbers=allowed_numbers,
                already_filtered=True,
            )
            if reply:
                remaining_typing = compute_human_typing_delay(reply) - (
                    time.monotonic() - typing_started_at
                )
                if remaining_typing > 0:
                    time.sleep(remaining_typing)
                _reply_throttled(
                    wa_client,
                    reply,
                    message,
                    chat_jid,
                    incoming.is_group,
                )
                preview = reply.replace("\n", " ")[:80]
                print(f"[WA Terkirim] ke {incoming.sender_id}: {preview}...")
        except Exception:
            logger.exception("Gagal memproses pesan WhatsApp masuk.")
        finally:
            limiter.release(incoming.sender_id)
            _send_presence_safe(wa_client, chat_jid, ChatPresence.CHAT_PRESENCE_PAUSED)

    @client.event(MessageEv)
    def on_message(wa_client: NewClient, message: MessageEv) -> None:
        try:
            msg_timestamp = getattr(message.Info, "Timestamp", None)
            if limiter.is_stale_message(msg_timestamp):
                logger.debug("Melewati pesan lama (backlog sebelum bot aktif).")
                return

            source = message.Info.MessageSource
            if bool(source.IsFromMe):
                return

            text = extract_text(message.Message) or ""
            if not text.strip():
                return

            chat_jid = source.Chat
            sender_jid = resolve_sender_jid(source, wa_client=wa_client)
            allowed_numbers = _get_allowed_numbers()

            incoming = IncomingWAMessage(
                sender_id=Jid2String(sender_jid),
                chat_id=Jid2String(chat_jid),
                text=text,
                is_group=bool(source.IsGroup),
                is_from_me=False,
            )
            if not should_handle_wa_message(
                incoming,
                ai_service=ai_service,
                group_trigger=settings.wa_group_trigger,
                safe_mode=settings.wa_safe_mode,
                allowed_numbers=allowed_numbers,
            ):
                if (
                    allowed_numbers
                    and not incoming.is_from_me
                    and not incoming.is_group
                    and incoming.text.strip()
                ):
                    print(
                        f"[WA Diabaikan] {incoming.sender_id} tidak ada di WA_ALLOWED_NUMBERS"
                    )
                return

            allowed, notice = limiter.acquire(incoming.sender_id)
            if not allowed:
                if notice:
                    _WORKER_POOL.submit(
                        _reply_throttled,
                        wa_client,
                        notice,
                        message,
                        chat_jid,
                        incoming.is_group,
                    )
                print(f"[WA Limit] pesan berturut-turut dari {incoming.sender_id} ditahan.")
                return

            _WORKER_POOL.submit(
                _process_and_reply,
                wa_client,
                message,
                chat_jid,
                incoming,
                allowed_numbers,
            )
        except Exception:
            logger.exception("Gagal menjadwalkan pesan WhatsApp masuk.")

    return client


def run_whatsapp_bot(
    db: DenkesDatabase | None = None,
    ai_service: GeminiChatService | None = None,
) -> None:
    """Connect to WhatsApp via QR scan (or cached session) and listen for messages."""
    write_wa_status("connecting", qr_data_uri="")
    print(
        "\n[WhatsApp] Menghubungkan bot Denkes...\n"
        "Jika QR Code muncul, buka WhatsApp di HP -> Perangkat Tertaut -> Tautkan Perangkat."
    )
    client = build_whatsapp_client(db=db, ai_service=ai_service)
    try:
        client.connect()
    except KeyboardInterrupt:
        write_wa_status("disconnected", qr_data_uri="")
        print("\n[WhatsApp] Bot Denkes dihentikan dengan aman.")


if __name__ == "__main__":
    run_whatsapp_bot()
