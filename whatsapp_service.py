from dataclasses import dataclass
from datetime import datetime, timezone
import json
import os

import segno

from ai_service import GeminiChatService
from config import normalize_phone_digits

WHATSAPP_MAX_TEXT_LENGTH = 4096
WA_STATUS_FILE = "wa_status.json"
_SAFE_TRIGGER_PREFIXES = ("!denkes", "/denkes", "cek", "nim", "nis", "tanya")


@dataclass(frozen=True)
class IncomingWAMessage:
    """Normalized incoming WhatsApp message from neonize or test fixtures."""

    sender_id: str
    chat_id: str
    text: str
    is_group: bool = False
    is_from_me: bool = False


def truncate_whatsapp_text(text: str) -> str:
    """Truncate text to fit within WhatsApp's single-message limit."""
    if len(text) <= WHATSAPP_MAX_TEXT_LENGTH:
        return text
    return text[: WHATSAPP_MAX_TEXT_LENGTH - 3].rstrip() + "..."


def qr_bytes_to_svg_data_uri(qr_data: bytes | str) -> str:
    """Convert raw WhatsApp QR payload into an SVG data URI for browser display."""
    return segno.make_qr(qr_data).svg_data_uri(scale=6)


def write_wa_status(
    status: str,
    qr_data_uri: str = "",
    status_file: str | None = None,
) -> dict[str, str]:
    """Persist current WhatsApp connection status and optional QR image URI."""
    target = status_file or WA_STATUS_FILE
    payload = {
        "status": status,
        "qr_data_uri": qr_data_uri,
        "updated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    tmp_path = f"{target}.tmp"
    with open(tmp_path, "w", encoding="utf-8") as fh:
        json.dump(payload, fh)
    os.replace(tmp_path, target)
    return payload


def read_wa_status(status_file: str | None = None) -> dict[str, str]:
    """Read current WhatsApp connection status, returning idle defaults if missing."""
    target = status_file or WA_STATUS_FILE
    default_payload = {"status": "idle", "qr_data_uri": "", "updated_at": ""}
    if not os.path.exists(target):
        return default_payload
    try:
        with open(target, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        if not isinstance(data, dict):
            return default_payload
        return {
            "status": str(data.get("status") or "idle"),
            "qr_data_uri": str(data.get("qr_data_uri") or ""),
            "updated_at": str(data.get("updated_at") or ""),
        }
    except (OSError, ValueError):
        return default_payload


def _starts_with_trigger(lowered_text: str, trigger: str) -> bool:
    return lowered_text == trigger or lowered_text.startswith(f"{trigger} ")


def _matches_safe_mode_entry(
    cleaned_text: str,
    ai_service: GeminiChatService,
    group_trigger: str,
) -> bool:
    lowered = cleaned_text.lower()
    triggers = {t.strip().lower() for t in (*_SAFE_TRIGGER_PREFIXES, group_trigger) if t.strip()}
    if any(_starts_with_trigger(lowered, trig) for trig in triggers):
        return True
    return bool(ai_service.find_students_by_message(cleaned_text))


def should_handle_wa_message(
    msg: IncomingWAMessage,
    ai_service: GeminiChatService,
    group_trigger: str = "!denkes",
    safe_mode: bool = True,
    allowed_numbers: tuple[str, ...] = (),
) -> bool:
    """Return True if this incoming message should be handled by the Denkes bot."""
    if msg.is_from_me:
        return False

    if allowed_numbers:
        sender_digits = normalize_phone_digits(msg.sender_id)
        if sender_digits not in allowed_numbers:
            return False

    cleaned_text = (msg.text or "").strip()

    if msg.is_group:
        trigger = group_trigger.strip().lower()
        return bool(trigger and _starts_with_trigger(cleaned_text.lower(), trigger))

    if safe_mode and not ai_service.has_active_session(msg.sender_id):
        if not cleaned_text:
            return False
        return _matches_safe_mode_entry(cleaned_text, ai_service, group_trigger)

    return True


def handle_incoming_wa_message(
    msg: IncomingWAMessage,
    ai_service: GeminiChatService,
    group_trigger: str = "!denkes",
    safe_mode: bool = True,
    allowed_numbers: tuple[str, ...] = (),
) -> str | None:
    """Process an incoming WhatsApp message with optional safe mode and whitelist."""
    if not should_handle_wa_message(
        msg,
        ai_service=ai_service,
        group_trigger=group_trigger,
        safe_mode=safe_mode,
        allowed_numbers=allowed_numbers,
    ):
        return None

    cleaned_text = (msg.text or "").strip()

    if msg.is_group:
        return (
            "Demi menjaga privasi data kesehatan siswa, pengecekan kondisi anak "
            "hanya dilayani melalui *chat pribadi (japri)* langsung ke nomor bot Denkes ini.\n"
            "Silakan kirim pesan pribadi dengan nama siswa atau NIM/NIS (contoh: 2026001)."
        )

    if not cleaned_text:
        return (
            "Maaf, layanan Denkes saat ini hanya mendukung pesan teks. "
            "Silakan kirim nama siswa atau NIM/NIS (contoh: 2026001)."
        )

    reply = ai_service.generate_reply(msg.sender_id, cleaned_text)
    return truncate_whatsapp_text(reply)
