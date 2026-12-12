from concurrent.futures import ThreadPoolExecutor
import logging
import os

from neonize.client import NewClient
from neonize.events import ConnectedEv, DisconnectedEv, MessageEv
from neonize.utils.enum import ChatPresence, ChatPresenceMedia
from neonize.utils.jid import Jid2String
from neonize.utils.message import extract_text
import segno

from ai_service import GeminiChatService
from config import get_settings
from database import DenkesDatabase
from whatsapp_service import (
    IncomingWAMessage,
    MessageRateLimiter,
    handle_incoming_wa_message,
    qr_bytes_to_svg_data_uri,
    should_handle_wa_message,
    write_wa_status,
)

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

_WORKER_POOL = ThreadPoolExecutor(max_workers=8, thread_name_prefix="wa-bot")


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


def build_whatsapp_client() -> NewClient:
    """Create and configure the neonize WhatsApp client for Denkes."""
    settings = get_settings()
    db = DenkesDatabase(settings.denkes_db_path)
    db.init_db(seed=True)
    ai_service = GeminiChatService(db=db)
    limiter = MessageRateLimiter(
        max_message_age_seconds=settings.wa_max_message_age_seconds,
        cooldown_seconds=settings.wa_cooldown_seconds,
        max_messages_per_minute=settings.wa_max_messages_per_minute,
    )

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
    def on_connected(_: NewClient, __: ConnectedEv) -> None:
        write_wa_status("connected", qr_data_uri="")
        print("\n[WhatsApp] Bot Denkes terhubung ke WhatsApp dan siap menerima pesan!")

    @client.event(DisconnectedEv)
    def on_disconnected(_: NewClient, __: DisconnectedEv) -> None:
        write_wa_status("disconnected", qr_data_uri="")
        logger.warning("Koneksi WhatsApp terputus.")

    def _process_and_reply(
        wa_client: NewClient,
        message: MessageEv,
        chat_jid: object,
        incoming: IncomingWAMessage,
    ) -> None:
        print(f"[WA Masuk] {incoming.sender_id}: {incoming.text}")
        _send_presence_safe(wa_client, chat_jid, ChatPresence.CHAT_PRESENCE_COMPOSING)
        try:
            reply = handle_incoming_wa_message(
                incoming,
                ai_service=ai_service,
                group_trigger=settings.wa_group_trigger,
                safe_mode=settings.wa_safe_mode,
                allowed_numbers=settings.wa_allowed_numbers,
                already_filtered=True,
            )
            if reply:
                wa_client.reply_message(reply, message)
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
                print("[WA Lewati] pesan lama (backlog sebelum bot aktif).")
                return

            source = message.Info.MessageSource
            chat_jid = source.Chat
            sender_jid = (
                source.Sender
                if source.Sender and not source.Sender.IsEmpty
                else chat_jid
            )
            text = extract_text(message.Message) or ""

            incoming = IncomingWAMessage(
                sender_id=Jid2String(sender_jid),
                chat_id=Jid2String(chat_jid),
                text=text,
                is_group=bool(source.IsGroup),
                is_from_me=bool(source.IsFromMe),
            )
            if not should_handle_wa_message(
                incoming,
                ai_service=ai_service,
                group_trigger=settings.wa_group_trigger,
                safe_mode=settings.wa_safe_mode,
                allowed_numbers=settings.wa_allowed_numbers,
            ):
                return

            allowed, notice = limiter.acquire(incoming.sender_id)
            if not allowed:
                if notice:
                    _WORKER_POOL.submit(wa_client.reply_message, notice, message)
                print(f"[WA Limit] pesan berturut-turut dari {incoming.sender_id} ditahan.")
                return

            _WORKER_POOL.submit(_process_and_reply, wa_client, message, chat_jid, incoming)
        except Exception:
            logger.exception("Gagal menjadwalkan pesan WhatsApp masuk.")

    return client


def run_whatsapp_bot() -> None:
    """Connect to WhatsApp via QR scan (or cached session) and listen for messages."""
    write_wa_status("connecting", qr_data_uri="")
    print(
        "\n[WhatsApp] Menghubungkan bot Denkes...\n"
        "Jika QR Code muncul, buka WhatsApp di HP -> Perangkat Tertaut -> Tautkan Perangkat."
    )
    client = build_whatsapp_client()
    client.connect()


if __name__ == "__main__":
    run_whatsapp_bot()
