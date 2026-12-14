from datetime import datetime
import logging
import re
import threading
import time
from typing import Any, Callable

from google import genai
from google.genai import types

from config import Settings, get_settings
from database import DenkesDatabase

logger = logging.getLogger(__name__)

MAX_HISTORY_MESSAGES = 8
HEALTH_HISTORY_LIMIT = 3
HEALTH_FAQ_CACHE_MAX_SIZE = 200

_DATE_PATTERN = re.compile(r"\b(\d{2}[-/]\d{2}[-/]\d{4}|\d{4}[-/]\d{2}[-/]\d{2})\b")
_TOKEN_PATTERN = re.compile(r"[A-Za-z0-9_-]+")
_FILLER_WORDS = {
    "cek",
    "!denkes",
    "/denkes",
    "denkes",
    "tanya",
    "nim",
    "nis",
    "nrp",
    "siswa",
    "anak",
    "id",
    "info",
    "data",
    "halo",
    "assalamualaikum",
    "tolong",
}
_GREETING_ONLY_MESSAGES = {
    "halo",
    "hai",
    "hi",
    "hello",
    "p",
    "tes",
    "test",
    "assalamualaikum",
    "menu",
    "help",
    "bantuan",
    "!denkes",
    "/denkes",
    "cek",
    "tanya",
}
_IDENTITY_ONLY_WORDS = _FILLER_WORDS | {
    "saya",
    "aku",
    "ini",
    "orang",
    "tua",
    "ortu",
    "wali",
    "dari",
    "pak",
    "bu",
    "bapak",
    "ibu",
    "mas",
    "mbak",
    "nama",
    "nya",
}
_OPEN_QUESTION_MARKERS = (
    "perlu ",
    "dijenguk",
    "pulang",
    "kapan ",
    "kenapa ",
    "mengapa ",
    "apakah ",
    "boleh ",
    "saran",
    "menurut",
    "bagaimana update",
)
_SWITCH_PREFIXES = ("cek ", "nim ", "nis ", "nrp ", "!denkes ", "/denkes ")


_PARENT_NAME_PREFIXES = (
    "perkenalkan nama saya ",
    "perkenalkan saya ",
    "halo nama saya ",
    "halo saya ",
    "nama saya ",
    "perkenalkan ",
    "saya ",
    "ini ",
)

_MALE_TITLES = {
    "bapak",
    "pak",
    "bpk",
    "bp",
    "ayah",
    "papa",
    "abi",
    "abah",
    "mas",
    "bang",
    "abang",
    "om",
    "mr",
    "tuan",
    "tn",
    "haji",
    "ustadz",
    "ust",
    "drs",
}
_FEMALE_TITLES = {
    "ibu",
    "bu",
    "ny",
    "nyonya",
    "bunda",
    "mama",
    "umi",
    "ummi",
    "mbak",
    "mba",
    "teteh",
    "teh",
    "tante",
    "mrs",
    "ms",
    "miss",
    "hj",
    "hajah",
    "hajjah",
    "ustadzah",
    "dra",
}
_UNISEX_NAMES = {
    "dwi",
    "eka",
    "tri",
    "cahya",
    "nur",
    "ari",
    "arie",
    "andi",
    "nanda",
    "febri",
    "febry",
    "kurnia",
    "restu",
    "rizky",
    "rizki",
    "bintang",
    "novi",
    "yuli",
    "lutfi",
    "luthfi",
}
_FEMALE_SUFFIXES = ("wati", "ningsih", "ningrum")
_MALE_NAMES = {
    "ahmad",
    "agus",
    "akbar",
    "ali",
    "amir",
    "anton",
    "arif",
    "bagas",
    "bagus",
    "bambang",
    "bayu",
    "budi",
    "darmawan",
    "dedi",
    "dedy",
    "deni",
    "dharma",
    "dimas",
    "doni",
    "eko",
    "fajar",
    "farhan",
    "fauzan",
    "firmansyah",
    "galih",
    "gilang",
    "gunawan",
    "hadi",
    "hafiz",
    "hakim",
    "hamzah",
    "hanif",
    "hari",
    "haryanto",
    "hasan",
    "hendra",
    "hendri",
    "hendro",
    "heri",
    "herman",
    "hidayat",
    "ilham",
    "imam",
    "indra",
    "irfan",
    "irwan",
    "ismail",
    "ivan",
    "joko",
    "kemal",
    "kevin",
    "khairul",
    "lukman",
    "maulana",
    "muhammad",
    "mulyono",
    "nugroho",
    "pandu",
    "panji",
    "prabowo",
    "purnomo",
    "putra",
    "rahmat",
    "rendi",
    "rendra",
    "reza",
    "ridho",
    "ridwan",
    "riko",
    "rio",
    "riyanto",
    "rizal",
    "rohman",
    "rudi",
    "rudy",
    "rusli",
    "ryan",
    "saiful",
    "satria",
    "setiawan",
    "sigit",
    "slamet",
    "soleh",
    "sudirman",
    "sugeng",
    "suharto",
    "sulaiman",
    "supriadi",
    "surya",
    "susanto",
    "sutrisno",
    "syahrul",
    "taufik",
    "teguh",
    "tono",
    "triyono",
    "umar",
    "usman",
    "wahyu",
    "wawan",
    "wibowo",
    "widodo",
    "yanto",
    "yogi",
    "yuda",
    "yudha",
    "yusuf",
    "zainal",
    "zaki",
    "zulkarnaen",
}
_FEMALE_NAMES = {
    "aisyah",
    "alya",
    "amalia",
    "amanda",
    "amelia",
    "ana",
    "anggun",
    "ani",
    "anisa",
    "annisa",
    "aprilia",
    "arni",
    "asri",
    "astuti",
    "aulia",
    "ayu",
    "aziza",
    "azizah",
    "bella",
    "bunga",
    "citra",
    "dewi",
    "diah",
    "dian",
    "dina",
    "dinda",
    "eni",
    "erika",
    "erna",
    "eva",
    "farah",
    "fatimah",
    "fitri",
    "fitria",
    "fitriani",
    "hana",
    "hani",
    "hannah",
    "hartati",
    "hayati",
    "ida",
    "indah",
    "indri",
    "intan",
    "ira",
    "irma",
    "kartika",
    "khodijah",
    "khotijah",
    "kumala",
    "laila",
    "laras",
    "lestari",
    "lia",
    "lilis",
    "linda",
    "lisa",
    "maya",
    "mega",
    "mei",
    "melati",
    "mira",
    "mutiara",
    "nadia",
    "nadya",
    "nafila",
    "nana",
    "neneng",
    "nia",
    "nina",
    "nisa",
    "nurul",
    "oktavia",
    "puspa",
    "puspita",
    "putri",
    "rahayu",
    "rahma",
    "rahmawati",
    "rani",
    "ratih",
    "ratna",
    "rina",
    "rini",
    "risma",
    "rosita",
    "santi",
    "sarah",
    "sari",
    "selvi",
    "shinta",
    "sinta",
    "siska",
    "siti",
    "sri",
    "suci",
    "sulastri",
    "sumiati",
    "susanti",
    "susi",
    "syifa",
    "tari",
    "tiara",
    "tika",
    "tina",
    "tuti",
    "ulfah",
    "utami",
    "vera",
    "vina",
    "wahyuni",
    "widya",
    "wulan",
    "yani",
    "yanti",
    "yasmin",
    "yuni",
    "yunita",
    "zahra",
    "zainab",
}


def detect_gender_salutation(name: str) -> tuple[str, str]:
    """Detect probable gender and polite Indonesian salutation from a name/title.

    Returns ("male", "Bapak"), ("female", "Ibu"), or ("unknown", "Bapak/Ibu").
    """
    tokens = re.findall(r"[a-z]+", (name or "").lower())
    if not tokens:
        return "unknown", "Bapak/Ibu"

    first = tokens[0]
    if first in _MALE_TITLES:
        return "male", "Bapak"
    if first in _FEMALE_TITLES:
        return "female", "Ibu"

    if first in _MALE_NAMES:
        return "male", "Bapak"
    if first in _FEMALE_NAMES:
        return "female", "Ibu"

    for tok in tokens[1:]:
        if tok in _FEMALE_NAMES or (len(tok) >= 5 and tok.endswith(_FEMALE_SUFFIXES)):
            return "female", "Ibu"
        if tok in _MALE_NAMES:
            return "male", "Bapak"

    if len(first) >= 5 and first.endswith(_FEMALE_SUFFIXES):
        return "female", "Ibu"

    return "unknown", "Bapak/Ibu"


def _format_parent_display_name(parent_name: str, salutation: str) -> str:
    """Normalize name capitalization and prefix Bapak/Ibu unless a title is already present."""
    cleaned = " ".join((parent_name or "").split())
    if not cleaned:
        return ""
    formatted = " ".join(
        word.capitalize() if word.islower() else word
        for word in cleaned.split(" ")
    )
    if salutation not in {"Bapak", "Ibu"}:
        return formatted
    tokens = re.findall(r"[a-z]+", formatted.lower())
    if tokens and tokens[0] in (_MALE_TITLES | _FEMALE_TITLES):
        return formatted
    return f"{salutation} {formatted}"


def _extract_parent_name(raw: str) -> str | None:
    """Clean and validate a parent/guardian name from onboarding input."""
    cleaned = (raw or "").strip().strip(":,.- ")
    lowered = cleaned.lower()
    for prefix in _PARENT_NAME_PREFIXES:
        if lowered.startswith(prefix):
            cleaned = cleaned[len(prefix) :].strip().strip(":,.- ")
            break
    if len(cleaned) < 2 or cleaned.isdigit() or not any(ch.isalpha() for ch in cleaned):
        return None
    return cleaned


def extract_nis_candidate(message: str) -> str | None:
    """Extract a student NIM/NIS/NRP token from free-form text."""
    text = (message or "").strip()
    if not text:
        return None

    without_dates = _DATE_PATTERN.sub(" ", text)
    for token in _TOKEN_PATTERN.findall(without_dates):
        if token.lower() in _FILLER_WORDS:
            continue
        if len(token) >= 3 and any(ch.isdigit() for ch in token):
            return token
    return None


def _is_pure_identity_message(message: str, student: dict[str, Any]) -> bool:
    """Return True if the message only identifies the student without asking a specific question."""
    text = (message or "").strip()
    if not text or "?" in text:
        return False

    identity_tokens = set(_IDENTITY_ONLY_WORDS)
    identity_tokens.add(student["nis_nrp"].strip().lower())
    for field in (student.get("nama", ""), student.get("nama_orang_tua", "")):
        for word in re.findall(r"[a-z0-9_-]+", field.lower()):
            identity_tokens.add(word)

    remaining = [
        tok
        for tok in re.findall(r"[a-z0-9_-]+", text.lower())
        if tok not in identity_tokens
    ]
    return len(remaining) == 0


def _build_opening_greeting(
    incoming_message: str = "", hour: int | None = None
) -> str:
    """Build a warm, time-aware or salam-aware Indonesian opening greeting."""
    lowered = (incoming_message or "").strip().lower()
    if "assalam" in lowered or lowered in {"salam", "assalamualaikum wr wb"}:
        return "Waalaikumsalam warahmatullahi wabarakatuh, Bapak/Ibu. 🙏"

    current_hour = datetime.now().hour if hour is None else hour
    if 4 <= current_hour < 11:
        period = "pagi"
    elif 11 <= current_hour < 15:
        period = "siang"
    elif 15 <= current_hour < 18:
        period = "sore"
    else:
        period = "malam"
    return f"Halo, selamat {period}, Bapak/Ibu. 🙏"


def _format_update_lines(update: dict[str, Any]) -> list[str]:
    lines = [
        f"• Tanggal: {update['tanggal']}",
        f"• Status: *{update['status_kesehatan']}*",
    ]
    if update.get("suhu_tubuh"):
        lines.append(f"• Suhu Tubuh: {update['suhu_tubuh']}")
    if update.get("keluhan"):
        lines.append(f"• Keluhan: {update['keluhan']}")
    if update.get("tindakan_medis"):
        lines.append(f"• Tindakan Medis: {update['tindakan_medis']}")
    if update.get("catatan_denkes"):
        lines.append(f"• Catatan Denkes: {update['catatan_denkes']}")
    if update.get("petugas"):
        lines.append(f"• Petugas: {update['petugas']}")
    return lines


def _format_student_summary(
    student: dict[str, Any],
    updates: list[dict[str, Any]],
    salutation: str = "Bapak/Ibu",
) -> str:
    header = [
        "📋 *Informasi Kesehatan Siswa Denkes*",
        f"• Nama Siswa: *{student['nama']}* (NIM/NIS: {student['nis_nrp']})",
    ]
    if student.get("barak_kamar"):
        header.append(f"• Barak/Kamar: {student['barak_kamar']}")

    if not updates:
        header.append(
            "\nBelum ada catatan pemeriksaan kesehatan harian dari Denkes untuk siswa ini."
        )
    else:
        header.append("\n🩺 *Update Kesehatan Terbaru Denkes:*")
        header.extend(_format_update_lines(updates[0]))

    header.append(
        f"\nJika ada detail kondisi ananda yang ingin ditanyakan, silakan langsung kirim pesan ya {salutation}. "
        "Ketik *menu* (atau *0*) untuk kembali ke menu utama, */status* untuk cek ulang, "
        "atau */keluar* jika sudah selesai. 😊"
    )
    return "\n".join(header)


def _try_fast_path_answer(
    student: dict[str, Any],
    updates: list[dict[str, Any]],
    message: str,
    salutation: str = "Bapak/Ibu",
) -> str | None:
    """Return an instant SQLite-backed answer for common Denkes queries without calling AI."""
    lowered = (message or "").strip().lower()
    if not lowered:
        return None

    if lowered in {"/status", "status", "cek"}:
        return _format_student_summary(student, updates, salutation=salutation)

    if any(marker in lowered for marker in _OPEN_QUESTION_MARKERS):
        return None

    name_label = f"{student['nama']} ({student['nis_nrp']})"
    if not updates:
        return (
            f"Belum ada catatan pemeriksaan kesehatan harian dari Denkes untuk {name_label}."
        )

    latest = updates[0]

    if any(k in lowered for k in ("riwayat", "sebelumnya", "kemarin", "history", "perkembangan")):
        lines = [f"📋 *Riwayat Update Kesehatan Denkes untuk {name_label}:*"]
        for update in updates[:HEALTH_HISTORY_LIMIT]:
            lines.append("")
            lines.extend(_format_update_lines(update))
        return "\n".join(lines)

    if any(k in lowered for k in ("suhu", "temperatur")):
        suhu = latest.get("suhu_tubuh") or "Belum tercatat"
        return (
            f"Suhu tubuh {name_label} pada {latest['tanggal']}: {suhu}\n"
            f"Status Kesehatan: {latest['status_kesehatan']}"
        )

    if any(k in lowered for k in ("obat", "tindakan", "penanganan", "terapi", "dikasih apa", "diberi apa")):
        tindakan = latest.get("tindakan_medis") or "Belum ada tindakan medis tercatat"
        catatan = latest.get("catatan_denkes") or "-"
        return (
            f"Tindakan/Obat Denkes untuk {name_label} ({latest['tanggal']}):\n"
            f"• Tindakan: {tindakan}\n"
            f"• Catatan Denkes: {catatan}"
        )

    if any(k in lowered for k in ("keluhan", "gejala", "sakit apa")):
        keluhan = latest.get("keluhan") or "Tidak ada keluhan tercatat"
        return (
            f"Keluhan {name_label} pada {latest['tanggal']}: {keluhan}\n"
            f"Status Kesehatan: {latest['status_kesehatan']}"
        )

    if any(k in lowered for k in ("petugas", "dokter", "perawat", "pemeriksa")):
        petugas = latest.get("petugas") or "Belum tercatat"
        return f"Petugas Denkes yang memeriksa {name_label} ({latest['tanggal']}): {petugas}"

    return None


def _build_denkes_context(
    student: dict[str, Any], updates: list[dict[str, Any]]
) -> str:
    lines = [
        "=== DATA RESMI SISWA ===",
        f"Nama: {student['nama']}",
        f"NIM/NIS: {student['nis_nrp']}",
        f"Barak/Kamar: {student.get('barak_kamar') or '-'}",
        f"Nama Orang Tua/Wali: {student.get('nama_orang_tua') or '-'}",
        "",
        "=== RIWAYAT UPDATE KESEHATAN DENKES (TERBARU DI ATAS) ===",
    ]
    if not updates:
        lines.append("Belum ada data pemeriksaan harian dari Denkes.")
    else:
        for update in updates:
            lines.extend(_format_update_lines(update))
    return "\n".join(lines)


def _build_parent_instruction_line(
    parent_name: str | None,
    salutation: str,
    prefix: str = "Nama Orang Tua/Wali yang bertanya",
) -> str:
    if not parent_name:
        return ""
    display_name = _format_parent_display_name(parent_name, salutation)
    if not display_name:
        return ""
    return f"{prefix}: {display_name}\nSapaan wajib untuk pengguna ini: {salutation}.\n"


def _normalize_faq_key(text: str) -> str:
    """Normalize a short health question for shared FAQ response caching."""
    collapsed = " ".join((text or "").strip().lower().split())
    return collapsed.rstrip("?!., ")


def _is_rate_limit_error(exc: Exception) -> bool:
    code = getattr(exc, "code", None) or getattr(exc, "status_code", None)
    if code == 429:
        return True
    msg = str(exc)
    return "429" in msg or "RESOURCE_EXHAUSTED" in msg


class GeminiChatService:
    """Manages free-form identity detection, instant fast-path answers, and Gemini Q&A."""

    def __init__(
        self,
        db: DenkesDatabase | None = None,
        settings_provider: Callable[[], Settings] = get_settings,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._settings_provider = settings_provider
        self._db = db or DenkesDatabase(settings_provider().denkes_db_path)
        self._clock = clock
        self._sleep = sleep
        self._lock = threading.Lock()
        initial_settings = settings_provider()
        self._gemini_semaphore = threading.Semaphore(
            max(1, initial_settings.gemini_max_concurrent_requests)
        )
        self._awaiting_name: set[str] = set()
        self._parent_names: dict[str, str] = {}
        self._parent_salutations: dict[str, str] = {}
        self._greeted_senders: set[str] = set()
        self._verified_students: dict[str, int] = {}
        self._histories: dict[str, list[types.Content]] = {}
        self._last_seen: dict[str, float] = {}
        self._health_faq_cache: dict[tuple[str, str], tuple[float, str]] = {}
        self._client: genai.Client | None = None
        self._client_api_key: str | None = None

        try:
            if initial_settings.has_gemini_config:
                self._get_client(initial_settings.gemini_api_key)
        except Exception:
            logger.debug("Pre-inisialisasi client Gemini dilewati.", exc_info=True)

    def set_database(self, db: DenkesDatabase) -> None:
        """Replace the active database instance and clear active sessions."""
        with self._lock:
            self._db = db
            self._awaiting_name.clear()
            self._parent_names.clear()
            self._parent_salutations.clear()
            self._greeted_senders.clear()
            self._verified_students.clear()
            self._histories.clear()
            self._last_seen.clear()
            self._health_faq_cache.clear()

    def _get_client(self, api_key: str) -> genai.Client:
        if self._client is None or self._client_api_key != api_key:
            self._client = genai.Client(api_key=api_key)
            self._client_api_key = api_key
        return self._client

    def reset_history(self, sender: str) -> None:
        """Clear stored session and conversation history for a sender."""
        with self._lock:
            self._awaiting_name.discard(sender)
            self._parent_names.pop(sender, None)
            self._parent_salutations.pop(sender, None)
            self._greeted_senders.discard(sender)
            self._verified_students.pop(sender, None)
            self._histories.pop(sender, None)
            self._last_seen.pop(sender, None)

    def _evict_expired_sessions_locked(self, now: float) -> None:
        ttl_minutes = self._settings_provider().session_ttl_minutes
        if ttl_minutes <= 0:
            return
        ttl_seconds = ttl_minutes * 60.0
        expired = [
            key
            for key, last_ts in self._last_seen.items()
            if (now - last_ts) >= ttl_seconds
        ]
        for key in expired:
            self._last_seen.pop(key, None)
            self._awaiting_name.discard(key)
            self._parent_names.pop(key, None)
            self._parent_salutations.pop(key, None)
            self._greeted_senders.discard(key)
            self._verified_students.pop(key, None)
            self._histories.pop(key, None)

    def get_history(self, sender: str) -> list[types.Content]:
        """Return a copy of the stored conversation history for a sender."""
        with self._lock:
            return list(self._histories.get(sender, []))

    def get_verified_student_id(self, sender: str) -> int | None:
        """Return the currently active student ID for a sender, if any."""
        with self._lock:
            return self._verified_students.get(sender)

    def get_parent_salutation(self, sender: str) -> str:
        """Return the detected polite salutation (Bapak, Ibu, or Bapak/Ibu) for a sender."""
        with self._lock:
            return self._parent_salutations.get(sender, "Bapak/Ibu")

    def has_active_session(self, sender: str) -> bool:
        """Return True if the sender is onboarding, greeted, or viewing a student."""
        now = self._clock()
        with self._lock:
            self._evict_expired_sessions_locked(now)
            return (
                sender in self._awaiting_name
                or sender in self._verified_students
                or sender in self._greeted_senders
            )

    def find_students_by_message(self, message: str) -> list[dict[str, Any]]:
        """Find matching students from NIM, student name, or parent name in text."""
        return self._db.find_students_in_text(message)

    def find_student_by_message(self, message: str) -> dict[str, Any] | None:
        """Return the uniquely matched student in message, if exactly one matches."""
        matches = self.find_students_by_message(message)
        return matches[0] if len(matches) == 1 else None

    def _set_active_student(self, sender: str, student_id: int) -> None:
        with self._lock:
            previous_id = self._verified_students.get(sender)
            self._verified_students[sender] = student_id
            if previous_id != student_id:
                self._histories.pop(sender, None)

    @staticmethod
    def _ask_name_message(incoming_message: str = "") -> str:
        greeting = _build_opening_greeting(incoming_message)
        return (
            f"{greeting}\n\n"
            "*Selamat datang di Layanan Informasi Kesehatan Denkes.*\n"
            "Kami adalah layanan resmi yang siap membantu Bapak/Ibu memantau kondisi kesehatan "
            "harian putra/putri di asrama serta melayani pertanyaan seputar dunia kesehatan.\n\n"
            "Agar kami dapat melayani dengan lebih nyaman, silakan sebutkan *nama Bapak/Ibu* "
            "terlebih dahulu ya. 😊"
        )

    @staticmethod
    def _menu_message(
        parent_name: str | None = None,
        salutation: str = "Bapak/Ibu",
    ) -> str:
        lines: list[str] = []
        if parent_name:
            display_name = _format_parent_display_name(parent_name, salutation)
            lines.append(
                f"Terima kasih, *{display_name}*. Senang dapat membantu {salutation} hari ini. 🙏"
            )
        else:
            lines.append("*Selamat datang di Layanan Informasi Kesehatan Denkes.* 🙏")

        lines.extend(
            [
                "",
                "📋 Daftar Menu:",
                "1. Cek Kondisi Kesehatan Siswa — ketik *1*, atau langsung tulis nama siswa / NIS.",
                "2. Tanya Seputar Dunia Kesehatan — ketik *2*, atau langsung ajukan pertanyaan kesehatan.",
                "3. Akhiri Sesi — ketik *3* atau */keluar*.",
                "",
                f"Silakan pilih menu di atas atau langsung sampaikan keperluan {salutation}. 😊",
            ]
        )
        return "\n".join(lines)

    def _call_gemini(
        self,
        sender: str,
        cleaned_message: str,
        system_instruction: str,
        settings: Settings,
    ) -> str | None:
        with self._lock:
            history = list(self._histories.get(sender, []))
        user_content = types.Content(
            role="user",
            parts=[types.Part.from_text(text=cleaned_message)],
        )
        contents = [*history, user_content]

        config_kwargs: dict[str, Any] = {
            "system_instruction": system_instruction,
            "max_output_tokens": settings.gemini_max_output_tokens,
        }
        if settings.gemini_thinking_budget >= 0:
            config_kwargs["thinking_config"] = types.ThinkingConfig(
                thinking_budget=settings.gemini_thinking_budget
            )

        try:
            client = self._get_client(settings.gemini_api_key)
            with self._gemini_semaphore:
                for attempt in range(2):
                    try:
                        try:
                            response = client.models.generate_content(
                                model=settings.gemini_model,
                                contents=contents,
                                config=types.GenerateContentConfig(**config_kwargs),
                            )
                        except Exception as exc:
                            if "thinking_config" in config_kwargs and (
                                getattr(exc, "code", None) == 400
                                or getattr(exc, "status_code", None) == 400
                                or "INVALID_ARGUMENT" in str(exc)
                            ):
                                logger.warning(
                                    "Model %s menolak thinking_config; mencoba ulang tanpa thinking_config.",
                                    settings.gemini_model,
                                )
                                fallback_kwargs = {
                                    k: v
                                    for k, v in config_kwargs.items()
                                    if k != "thinking_config"
                                }
                                response = client.models.generate_content(
                                    model=settings.gemini_model,
                                    contents=contents,
                                    config=types.GenerateContentConfig(**fallback_kwargs),
                                )
                            else:
                                raise
                        break
                    except Exception as exc:
                        if attempt == 0 and _is_rate_limit_error(exc):
                            logger.warning(
                                "Gemini API rate limit (429) untuk %s; mencoba ulang dalam 1.5 detik.",
                                sender,
                            )
                            self._sleep(1.5)
                            continue
                        raise
            reply_text = (response.text or "").strip()
            if not reply_text:
                return None
        except Exception:
            logger.exception("Gagal memanggil Gemini API untuk pengirim %s", sender)
            return None

        model_content = types.Content(
            role="model",
            parts=[types.Part.from_text(text=reply_text)],
        )
        with self._lock:
            self._histories[sender] = [*contents, model_content][-MAX_HISTORY_MESSAGES:]
        return reply_text

    def generate_reply(self, sender: str, message: str) -> str:
        """Handle Denkes student lookups and health-only Gemini Q&A."""
        cleaned_message = message.strip()
        if not cleaned_message:
            return "Silakan kirim pesan teks terlebih dahulu."

        lowered = cleaned_message.lower()
        now = self._clock()
        with self._lock:
            self._evict_expired_sessions_locked(now)
            is_awaiting_name = sender in self._awaiting_name
            is_greeted = (
                sender in self._verified_students or sender in self._greeted_senders
            )
            parent_name = self._parent_names.get(sender)
            salutation = self._parent_salutations.get(sender, "Bapak/Ibu")
            if is_awaiting_name or is_greeted:
                self._last_seen[sender] = now

        if lowered in {"/reset", "/keluar"} or (is_greeted and lowered == "3"):
            self.reset_history(sender)
            return (
                "Terima kasih telah menghubungi Layanan Informasi Kesehatan Denkes. 🙏\n"
                "Sesi telah diakhiri dan riwayat percakapan dihapus. "
                f"Silakan kirim pesan apa saja kapan pun {salutation} ingin memulai kembali. 😊"
            )

        if not is_awaiting_name and not is_greeted:
            with self._lock:
                self._awaiting_name.add(sender)
                self._last_seen[sender] = now
            return self._ask_name_message(cleaned_message)

        if is_awaiting_name:
            extracted_name = _extract_parent_name(cleaned_message)
            if extracted_name is None:
                return (
                    "Mohon tuliskan *nama Bapak/Ibu* terlebih dahulu ya agar kami dapat melayani "
                    "dengan nyaman (contoh: Bapak Hendra atau Ibu Ani). 😊"
                )

            _, detected_salutation = detect_gender_salutation(extracted_name)
            with self._lock:
                self._awaiting_name.discard(sender)
                self._greeted_senders.add(sender)
                self._parent_names[sender] = extracted_name
                self._parent_salutations[sender] = detected_salutation
                self._last_seen[sender] = now
            return self._menu_message(
                parent_name=extracted_name,
                salutation=detected_salutation,
            )

        if lowered in {
            "0",
            "menu",
            "/menu",
            "kembali",
            "kembali ke menu",
            "help",
            "bantuan",
            "!denkes",
            "/denkes",
        }:
            with self._lock:
                self._verified_students.pop(sender, None)
                self._histories.pop(sender, None)
            return self._menu_message(parent_name=parent_name, salutation=salutation)

        if lowered == "1":
            active_student_id = self.get_verified_student_id(sender)
            if active_student_id is not None:
                student = self._db.get_student_by_id(active_student_id)
                if student is not None:
                    updates = self._db.get_student_health_history(
                        active_student_id, limit=HEALTH_HISTORY_LIMIT
                    )
                    return _format_student_summary(student, updates, salutation=salutation)
            return (
                f"Baik {salutation}, silakan ketik *nama siswa* atau *NIS/NIM* "
                "untuk mengecek kondisi kesehatan ananda (ketik *menu* untuk kembali ke menu utama). 😊"
            )

        if lowered == "2":
            return (
                f"Baik {salutation}, silakan sampaikan pertanyaan {salutation} seputar *dunia kesehatan*. "
                "Kami siap membantu (ketik *menu* untuk kembali ke menu utama). 😊"
            )

        if lowered.startswith(("1 ", "2 ")):
            cleaned_message = cleaned_message[2:].strip()
            if not cleaned_message:
                return self._menu_message(parent_name=parent_name, salutation=salutation)
            lowered = cleaned_message.lower()

        matched_students = self.find_students_by_message(cleaned_message)
        if len(matched_students) > 1:
            options = "\n".join(
                f"- {s['nama']} (NIM/NIS: {s['nis_nrp']})"
                for s in matched_students[:5]
            )
            return (
                "Ditemukan beberapa siswa dengan nama yang mirip:\n"
                f"{options}\n"
                "Mohon balas dengan *NIM/NIS* atau nama lengkap siswa agar data tidak tertukar."
            )

        settings = self._settings_provider()

        if len(matched_students) == 1:
            student = matched_students[0]
            self._set_active_student(sender, student["id"])
            updates = self._db.get_student_health_history(
                student["id"], limit=HEALTH_HISTORY_LIMIT
            )
            if _is_pure_identity_message(cleaned_message, student):
                return _format_student_summary(student, updates, salutation=salutation)
            student_id = student["id"]
        else:
            student_id = self.get_verified_student_id(sender)
            if student_id is None:
                nis_candidate = extract_nis_candidate(cleaned_message)
                if nis_candidate is not None:
                    return (
                        f"Maaf, NIM/NIS '{nis_candidate}' belum terdaftar di data Denkes. "
                        "Mohon periksa kembali atau sebutkan nama lengkap siswa."
                    )

                if lowered in _GREETING_ONLY_MESSAGES:
                    return self._menu_message(parent_name=parent_name, salutation=salutation)

                if not settings.has_gemini_config:
                    return self._menu_message(parent_name=parent_name, salutation=salutation)

                cache_ttl = settings.health_cache_ttl_seconds
                with self._lock:
                    has_prior_history = bool(self._histories.get(sender))
                can_cache_faq = (
                    cache_ttl > 0
                    and len(cleaned_message) <= 160
                    and not has_prior_history
                )
                faq_norm = _normalize_faq_key(cleaned_message) if can_cache_faq else ""
                cache_key = (salutation, faq_norm) if faq_norm else None

                if cache_key is not None:
                    with self._lock:
                        cached = self._health_faq_cache.get(cache_key)
                        if cached is not None and (now - cached[0]) < cache_ttl:
                            cached_reply = cached[1]
                            self._histories[sender] = [
                                types.Content(
                                    role="user",
                                    parts=[types.Part.from_text(text=cleaned_message)],
                                ),
                                types.Content(
                                    role="model",
                                    parts=[types.Part.from_text(text=cached_reply)],
                                ),
                            ][-MAX_HISTORY_MESSAGES:]
                            return cached_reply
                        if cached is not None:
                            self._health_faq_cache.pop(cache_key, None)

                parent_line = _build_parent_instruction_line(
                    parent_name, salutation, prefix="Nama Orang Tua/Wali yang bertanya"
                )
                health_only_instruction = (
                    f"{settings.system_prompt}\n\n"
                    f"{parent_line}"
                    "ATURAN KHUSUS TOPIK KESEHATAN:\n"
                    "1. Kamu HANYA melayani pertanyaan seputar dunia kesehatan (kesehatan umum, gejala ringan, gizi, kebugaran, kebersihan, dan pertolongan pertama).\n"
                    "2. Jika pertanyaan di LUAR dunia kesehatan (misalnya politik, skor olahraga, coding, matematika, hiburan, atau topik umum lainnya), TOLAK dengan sopan dan jelaskan bahwa layanan ini khusus untuk informasi & edukasi kesehatan Denkes.\n"
                    "3. Berikan informasi edukatif yang singkat, jelas, dan aman. Jangan memberikan diagnosis pasti atau resep obat keras.\n"
                    f"4. Jika keluhan berat/darurat atau butuh pemeriksaan langsung, sarankan menghubungi {settings.denkes_piket_contact}. "
                    "Jika ingin mengecek kondisi spesifik siswa asrama, ingatkan untuk menyebut nama atau NIM/NIS siswa."
                )
                reply = self._call_gemini(
                    sender=sender,
                    cleaned_message=cleaned_message,
                    system_instruction=health_only_instruction,
                    settings=settings,
                )
                if reply is not None:
                    if cache_key is not None:
                        with self._lock:
                            if len(self._health_faq_cache) >= HEALTH_FAQ_CACHE_MAX_SIZE:
                                expired_keys = [
                                    k
                                    for k, (ts, _) in self._health_faq_cache.items()
                                    if (now - ts) >= cache_ttl
                                ]
                                for k in expired_keys:
                                    self._health_faq_cache.pop(k, None)
                                if len(self._health_faq_cache) >= HEALTH_FAQ_CACHE_MAX_SIZE:
                                    self._health_faq_cache.clear()
                            self._health_faq_cache[cache_key] = (now, reply)
                    return reply
                return (
                    "Maaf, layanan tanya-jawab kesehatan sedang mengalami kendala. "
                    f"Untuk kondisi mendesak silakan hubungi {settings.denkes_piket_contact}, "
                    "atau kirim nama/NIM siswa untuk cek catatan Denkes."
                )

            student = self._db.get_student_by_id(student_id)
            if student is None:
                self.reset_history(sender)
                return (
                    "Data siswa tidak ditemukan. Silakan kirim nama siswa atau NIM/NIS "
                    "(contoh: 2026001)."
                )
            updates = self._db.get_student_health_history(
                student_id, limit=HEALTH_HISTORY_LIMIT
            )

        fast_reply = _try_fast_path_answer(
            student, updates, cleaned_message, salutation=salutation
        )
        if fast_reply is not None:
            return fast_reply

        if not settings.has_gemini_config:
            return _format_student_summary(student, updates, salutation=salutation)

        denkes_context = _build_denkes_context(student, updates)
        parent_line = _build_parent_instruction_line(
            parent_name, salutation, prefix="Nama Orang Tua/Wali yang sedang bertanya"
        )
        system_instruction = (
            f"{settings.system_prompt}\n\n"
            f"{parent_line}"
            "ATURAN WAJIB:\n"
            "1. Untuk pertanyaan tentang kondisi siswa, jawab singkat dan HANYA berdasarkan DATA RESMI SISWA serta RIWAYAT UPDATE KESEHATAN DENKES di bawah (jangan mengarang diagnosis/resep di luar catatan).\n"
            "2. Kamu juga boleh menjawab edukasi kesehatan umum yang relevan secara singkat dan aman.\n"
            "3. Jika pertanyaan berada di LUAR dunia kesehatan (misalnya politik, olahraga, coding, PR pelajaran, hiburan, dll.), TOLAK dengan sopan karena layanan ini khusus informasi kesehatan Denkes.\n"
            f"4. Jika pertanyaan butuh tindakan medis langsung atau di luar data yang tercatat, arahkan untuk menghubungi {settings.denkes_piket_contact}.\n\n"
            f"{denkes_context}"
        )

        reply_text = self._call_gemini(
            sender=sender,
            cleaned_message=cleaned_message,
            system_instruction=system_instruction,
            settings=settings,
        )
        return (
            reply_text
            if reply_text is not None
            else _format_student_summary(student, updates, salutation=salutation)
        )
