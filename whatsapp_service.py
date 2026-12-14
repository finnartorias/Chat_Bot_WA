from collections import deque
from dataclasses import dataclass
from datetime import datetime, timezone
import json
import os
import random
import threading
import time
from typing import Callable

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


class MessageRateLimiter:
    """Thread-safe limiter to drop stale backlog and prevent per-sender message pileups."""

    def __init__(
        self,
        max_message_age_seconds: int = 60,
        cooldown_seconds: float = 2.0,
        max_messages_per_minute: int = 10,
        clock: Callable[[], float] = time.monotonic,
        wall_clock: Callable[[], float] = time.time,
    ) -> None:
        self.max_message_age_seconds = max_message_age_seconds
        self.cooldown_seconds = cooldown_seconds
        self.max_messages_per_minute = max_messages_per_minute
        self._clock = clock
        self._wall_clock = wall_clock
        self.started_at = self._wall_clock()
        self._lock = threading.Lock()
        self._in_flight: set[str] = set()
        self._recent_timestamps: dict[str, deque[float]] = {}
        self._last_notice_at: dict[str, float] = {}

    def is_stale_message(self, message_timestamp: int | float | None) -> bool:
        """Return True if the message is from offline backlog or older than allowed age."""
        if message_timestamp is None:
            return False
        ts = float(message_timestamp)
        if ts <= 0:
            return False
        if ts > 1_000_000_000_000:
            ts /= 1000.0
        if ts < (self.started_at - 5.0):
            return True
        if self.max_message_age_seconds > 0 and (self._wall_clock() - ts) > self.max_message_age_seconds:
            return True
        return False

    def acquire(self, sender_id: str) -> tuple[bool, str | None]:
        """Try to acquire processing slot for sender_id; returns (allowed, optional_notice)."""
        now = self._clock()
        with self._lock:
            if sender_id in self._in_flight:
                return False, None

            history = self._recent_timestamps.setdefault(sender_id, deque())
            while history and (now - history[0]) >= 60.0:
                history.popleft()

            if len(self._recent_timestamps) > 500:
                stale_senders = [
                    sid
                    for sid, dq in self._recent_timestamps.items()
                    if sid != sender_id
                    and sid not in self._in_flight
                    and (not dq or (now - dq[-1]) >= 60.0)
                ]
                for sid in stale_senders:
                    self._recent_timestamps.pop(sid, None)
                    self._last_notice_at.pop(sid, None)

            if history and self.cooldown_seconds > 0 and (now - history[-1]) < self.cooldown_seconds:
                return False, None

            if self.max_messages_per_minute > 0 and len(history) >= self.max_messages_per_minute:
                last_notice = self._last_notice_at.get(sender_id)
                if last_notice is None or (now - last_notice) >= 60.0:
                    self._last_notice_at[sender_id] = now
                    return (
                        False,
                        "Mohon tunggu sebentar, pesan Bapak/Ibu masuk terlalu cepat. "
                        "Silakan coba lagi dalam 1 menit.",
                    )
                return False, None

            self._in_flight.add(sender_id)
            history.append(now)
            return True, None

    def release(self, sender_id: str) -> None:
        """Release the in-flight processing slot for sender_id."""
        with self._lock:
            self._in_flight.discard(sender_id)


class OutboundReplyThrottle:
    """Thread-safe global reply pacer with random jitter to mimic human cadence."""

    def __init__(
        self,
        min_interval_seconds: float = 1.2,
        jitter_seconds: float = 0.8,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
        jitter_fn: Callable[[float, float], float] = random.uniform,
    ) -> None:
        self.min_interval_seconds = max(0.0, float(min_interval_seconds))
        self.jitter_seconds = max(0.0, float(jitter_seconds))
        self._clock = clock
        self._sleep = sleep
        self._jitter_fn = jitter_fn
        self._lock = threading.Lock()
        self._next_allowed_at: float | None = None

    def wait(self) -> float:
        """Reserve the next send slot and sleep outside the lock if needed."""
        if self.min_interval_seconds <= 0 and self.jitter_seconds <= 0:
            return 0.0
        with self._lock:
            now = self._clock()
            if self._next_allowed_at is None or now >= self._next_allowed_at:
                scheduled_at = now
                delay = 0.0
            else:
                scheduled_at = self._next_allowed_at
                delay = scheduled_at - now
            jitter = (
                max(0.0, float(self._jitter_fn(0.0, self.jitter_seconds)))
                if self.jitter_seconds > 0
                else 0.0
            )
            self._next_allowed_at = scheduled_at + self.min_interval_seconds + jitter
        if delay > 0:
            self._sleep(delay)
        return delay


def compute_human_typing_delay(
    text: str,
    min_seconds: float = 0.6,
    max_seconds: float = 1.8,
    jitter_fn: Callable[[float, float], float] = random.uniform,
) -> float:
    """Estimate natural typing duration proportional to reply length."""
    base = min(max_seconds, min_seconds + len(text or "") * 0.005)
    jitter = float(jitter_fn(-0.15, 0.25))
    return max(min_seconds, min(max_seconds, base + jitter))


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
    already_filtered: bool = False,
) -> str | None:
    """Process an incoming WhatsApp message with optional safe mode and whitelist."""
    if not already_filtered and not should_handle_wa_message(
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
