from dataclasses import dataclass
import os

from dotenv import load_dotenv

load_dotenv()

_DEFAULT_SYSTEM_PROMPT = (
    "Kamu adalah petugas Layanan Informasi Kesehatan Denkes asrama. "
    "Jawab pertanyaan orang tua secara alami seperti admin manusia yang ramah, sopan, singkat, dan menenangkan dalam bahasa Indonesia."
)


def _is_configured(value: str, placeholder_prefix: str) -> bool:
    cleaned = value.strip()
    return bool(cleaned) and not cleaned.startswith(placeholder_prefix)


def _parse_bool(raw: str | None, default: bool) -> bool:
    if raw is None or not raw.strip():
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on", "ya"}


def normalize_phone_digits(raw: str) -> str:
    """Extract normalized Indonesian phone digits (e.g., 0812... -> 62812...)."""
    base = (raw or "").split("@", 1)[0].split(":", 1)[0]
    digits = "".join(ch for ch in base if ch.isdigit())
    if digits.startswith("0"):
        digits = "62" + digits[1:]
    return digits


def _parse_phone_list(raw: str | None) -> tuple[str, ...]:
    if not raw:
        return ()
    result: list[str] = []
    for item in raw.split(","):
        normalized = normalize_phone_digits(item)
        if normalized:
            result.append(normalized)
    return tuple(result)


@dataclass(frozen=True)
class Settings:
    """Application configuration loaded from environment variables."""

    gemini_api_key: str
    gemini_model: str
    gemini_max_output_tokens: int
    gemini_thinking_budget: int
    system_prompt: str
    port: int
    denkes_db_path: str
    denkes_piket_contact: str
    wa_session_db: str
    wa_group_trigger: str
    wa_safe_mode: bool
    wa_allowed_numbers: tuple[str, ...]
    session_ttl_minutes: int
    wa_max_message_age_seconds: int
    wa_cooldown_seconds: float
    wa_max_messages_per_minute: int
    wa_reply_delay_seconds: float
    wa_reply_jitter_seconds: float
    gemini_max_concurrent_requests: int
    health_cache_ttl_seconds: int

    @property
    def has_gemini_config(self) -> bool:
        return _is_configured(self.gemini_api_key, "your_gemini_api_key")

    @property
    def has_whatsapp_session(self) -> bool:
        return os.path.exists(self.wa_session_db)


def get_settings() -> Settings:
    """Read current environment variables into a Settings instance."""
    return Settings(
        gemini_api_key=os.getenv("GEMINI_API_KEY", "").strip(),
        gemini_model=os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite").strip()
        or "gemini-3.5-flash-lite",
        gemini_max_output_tokens=int(os.getenv("GEMINI_MAX_OUTPUT_TOKENS", "180")),
        gemini_thinking_budget=int(os.getenv("GEMINI_THINKING_BUDGET", "-1")),
        system_prompt=os.getenv("SYSTEM_PROMPT", _DEFAULT_SYSTEM_PROMPT).strip()
        or _DEFAULT_SYSTEM_PROMPT,
        port=int(os.getenv("PORT", "8000")),
        denkes_db_path=os.getenv("DENKES_DB_PATH", "denkes.db").strip() or "denkes.db",
        denkes_piket_contact=os.getenv(
            "DENKES_PIKET_CONTACT", "Piket Denkes"
        ).strip()
        or "Piket Denkes",
        wa_session_db=os.getenv("WA_SESSION_DB", "wa_session.db").strip()
        or "wa_session.db",
        wa_group_trigger=os.getenv("WA_GROUP_TRIGGER", "!denkes").strip()
        or "!denkes",
        wa_safe_mode=_parse_bool(os.getenv("WA_SAFE_MODE"), default=False),
        wa_allowed_numbers=_parse_phone_list(os.getenv("WA_ALLOWED_NUMBERS")),
        session_ttl_minutes=int(os.getenv("SESSION_TTL_MINUTES", "30")),
        wa_max_message_age_seconds=int(os.getenv("WA_MAX_MESSAGE_AGE_SECONDS", "60")),
        wa_cooldown_seconds=float(os.getenv("WA_COOLDOWN_SECONDS", "2.0")),
        wa_max_messages_per_minute=int(os.getenv("WA_MAX_MESSAGES_PER_MINUTE", "10")),
        wa_reply_delay_seconds=max(
            0.0, float(os.getenv("WA_REPLY_DELAY_SECONDS", "1.2"))
        ),
        wa_reply_jitter_seconds=max(
            0.0, float(os.getenv("WA_REPLY_JITTER_SECONDS", "0.8"))
        ),
        gemini_max_concurrent_requests=max(
            1, int(os.getenv("GEMINI_MAX_CONCURRENT_REQUESTS", "3"))
        ),
        health_cache_ttl_seconds=max(
            0, int(os.getenv("HEALTH_CACHE_TTL_SECONDS", "600"))
        ),
    )
