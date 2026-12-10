from contextlib import contextmanager
from datetime import date, datetime, timezone
import re
import sqlite3
from typing import Any, Iterator

_IGNORED_PARENT_TITLES = {
    "bapak",
    "ibu",
    "pak",
    "bu",
    "wali",
    "haji",
    "hj",
    "tuan",
    "nyonya",
}


def _contains_whole_word(text_lower: str, word_lower: str) -> bool:
    cleaned = word_lower.strip()
    if not cleaned:
        return False
    return bool(re.search(rf"\b{re.escape(cleaned)}\b", text_lower))


def normalize_birth_date(raw: str) -> str | None:
    """Normalize DD-MM-YYYY, DD/MM/YYYY, or YYYY-MM-DD into YYYY-MM-DD."""
    cleaned = (raw or "").strip()
    if not cleaned:
        return None
    for fmt in ("%d-%m-%Y", "%d/%m/%Y", "%Y-%m-%d", "%Y/%m/%d"):
        try:
            return datetime.strptime(cleaned, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    return None


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class DenkesDatabase:
    """SQLite storage for students and daily Denkes health updates."""

    def __init__(self, db_path: str = "denkes.db") -> None:
        self.db_path = db_path

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.db_path, timeout=10.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def init_db(self, seed: bool = True) -> None:
        """Create tables if needed and optionally insert sample student records."""
        with self._connect() as conn:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS students (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    nis_nrp TEXT UNIQUE NOT NULL,
                    nama TEXT NOT NULL,
                    tanggal_lahir TEXT NOT NULL,
                    barak_kamar TEXT NOT NULL DEFAULT '',
                    nama_orang_tua TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS health_updates (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    student_id INTEGER NOT NULL,
                    tanggal TEXT NOT NULL,
                    status_kesehatan TEXT NOT NULL,
                    suhu_tubuh TEXT NOT NULL DEFAULT '',
                    keluhan TEXT NOT NULL DEFAULT '',
                    tindakan_medis TEXT NOT NULL DEFAULT '',
                    catatan_denkes TEXT NOT NULL DEFAULT '',
                    petugas TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (student_id) REFERENCES students(id) ON DELETE CASCADE
                )
                """
            )
            if not seed:
                return

            count = conn.execute("SELECT COUNT(*) FROM students").fetchone()[0]
            if count > 0:
                return

            now = _utc_now_iso()
            today = date.today().isoformat()
            cur1 = conn.execute(
                """
                INSERT INTO students (nis_nrp, nama, tanggal_lahir, barak_kamar, nama_orang_tua, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                ("2026001", "Ahmad Fauzan", "2008-08-15", "Barak A - Kamar 03", "Bapak Hendra", now),
            )
            cur2 = conn.execute(
                """
                INSERT INTO students (nis_nrp, nama, tanggal_lahir, barak_kamar, nama_orang_tua, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                ("2026002", "Budi Santoso", "2008-03-22", "Barak B - Kamar 01", "Ibu Sari", now),
            )
            conn.execute(
                """
                INSERT INTO health_updates (
                    student_id, tanggal, status_kesehatan, suhu_tubuh,
                    keluhan, tindakan_medis, catatan_denkes, petugas, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    cur1.lastrowid,
                    today,
                    "Sehat",
                    "36.6 C",
                    "Tidak ada keluhan",
                    "Pemeriksaan rutin pagi",
                    "Kondisi bugar, mengikuti apel dan pelajaran dengan baik.",
                    "Serka Dimas (Denkes)",
                    now,
                ),
            )
            conn.execute(
                """
                INSERT INTO health_updates (
                    student_id, tanggal, status_kesehatan, suhu_tubuh,
                    keluhan, tindakan_medis, catatan_denkes, petugas, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    cur2.lastrowid,
                    today,
                    "Observasi Poliklinik",
                    "37.8 C",
                    "Demam ringan dan batuk sejak tadi malam",
                    "Diberi parasetamol, vitamin C, dan istirahat di poliklinik",
                    "Kondisi stabil dan terus dipantau petugas jaga Denkes.",
                    "Sertu Rina (Denkes)",
                    now,
                ),
            )

    def add_student(
        self,
        nis_nrp: str,
        nama: str,
        tanggal_lahir: str = "",
        barak_kamar: str = "",
        nama_orang_tua: str = "",
    ) -> dict[str, Any]:
        """Insert a new student after validating NIS/NRP uniqueness and optional birth date."""
        clean_nis = nis_nrp.strip()
        clean_nama = nama.strip()
        raw_dob = (tanggal_lahir or "").strip()
        normalized_dob = normalize_birth_date(raw_dob) if raw_dob else ""
        if not clean_nis:
            raise ValueError("NIS/NRP wajib diisi.")
        if not clean_nama:
            raise ValueError("Nama siswa wajib diisi.")
        if raw_dob and not normalized_dob:
            raise ValueError(
                "Format tanggal lahir tidak valid. Gunakan DD-MM-YYYY atau YYYY-MM-DD."
            )

        now = _utc_now_iso()
        with self._connect() as conn:
            existing = conn.execute(
                "SELECT id FROM students WHERE LOWER(nis_nrp) = LOWER(?)",
                (clean_nis,),
            ).fetchone()
            if existing is not None:
                raise ValueError(f"NIS/NRP '{clean_nis}' sudah terdaftar.")

            cur = conn.execute(
                """
                INSERT INTO students (
                    nis_nrp, nama, tanggal_lahir, barak_kamar, nama_orang_tua, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    clean_nis,
                    clean_nama,
                    normalized_dob,
                    barak_kamar.strip(),
                    nama_orang_tua.strip(),
                    now,
                ),
            )
            row = conn.execute(
                "SELECT * FROM students WHERE id = ?", (cur.lastrowid,)
            ).fetchone()
            return dict(row)

    def add_health_update(
        self,
        student_id: int,
        tanggal: str,
        status_kesehatan: str,
        suhu_tubuh: str = "",
        keluhan: str = "",
        tindakan_medis: str = "",
        catatan_denkes: str = "",
        petugas: str = "",
    ) -> dict[str, Any]:
        """Insert a daily Denkes health update for an existing student."""
        clean_status = status_kesehatan.strip()
        if not clean_status:
            raise ValueError("Status kesehatan wajib diisi.")

        normalized_date = (
            normalize_birth_date(tanggal) if tanggal.strip() else date.today().isoformat()
        )
        if not normalized_date:
            raise ValueError("Format tanggal update tidak valid.")

        now = _utc_now_iso()
        with self._connect() as conn:
            student = conn.execute(
                "SELECT id FROM students WHERE id = ?", (student_id,)
            ).fetchone()
            if student is None:
                raise LookupError(f"Siswa dengan id {student_id} tidak ditemukan.")

            cur = conn.execute(
                """
                INSERT INTO health_updates (
                    student_id, tanggal, status_kesehatan, suhu_tubuh,
                    keluhan, tindakan_medis, catatan_denkes, petugas, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    student_id,
                    normalized_date,
                    clean_status,
                    suhu_tubuh.strip(),
                    keluhan.strip(),
                    tindakan_medis.strip(),
                    catatan_denkes.strip(),
                    petugas.strip(),
                    now,
                ),
            )
            row = conn.execute(
                "SELECT * FROM health_updates WHERE id = ?", (cur.lastrowid,)
            ).fetchone()
            return dict(row)

    def verify_student(self, nis_nrp: str, birth_date_raw: str) -> dict[str, Any] | None:
        """Verify student identity using NIS/NRP and birth date."""
        clean_nis = (nis_nrp or "").strip()
        normalized_dob = normalize_birth_date(birth_date_raw)
        if not clean_nis or not normalized_dob:
            return None

        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT * FROM students
                WHERE LOWER(nis_nrp) = LOWER(?) AND tanggal_lahir = ?
                """,
                (clean_nis, normalized_dob),
            ).fetchone()
            return dict(row) if row is not None else None

    def get_student_by_nis(self, nis_nrp: str) -> dict[str, Any] | None:
        """Fetch a student record by NIS/NRP (case-insensitive)."""
        clean_nis = (nis_nrp or "").strip()
        if not clean_nis:
            return None

        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM students WHERE LOWER(nis_nrp) = LOWER(?)",
                (clean_nis,),
            ).fetchone()
            return dict(row) if row is not None else None

    def get_student_by_id(self, student_id: int) -> dict[str, Any] | None:
        """Fetch a single student record by primary key."""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM students WHERE id = ?", (student_id,)
            ).fetchone()
            return dict(row) if row is not None else None

    def get_student_health_history(
        self, student_id: int, limit: int = 5
    ) -> list[dict[str, Any]]:
        """Fetch recent health updates for a student, newest first."""
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM health_updates
                WHERE student_id = ?
                ORDER BY tanggal DESC, id DESC
                LIMIT ?
                """,
                (student_id, limit),
            ).fetchall()
            return [dict(row) for row in rows]

    def list_students_with_latest_update(self) -> list[dict[str, Any]]:
        """List all students along with their latest health update."""
        with self._connect() as conn:
            students = conn.execute(
                "SELECT * FROM students ORDER BY nama ASC, id ASC"
            ).fetchall()
            result: list[dict[str, Any]] = []
            for s in students:
                student_dict = dict(s)
                latest = conn.execute(
                    """
                    SELECT * FROM health_updates
                    WHERE student_id = ?
                    ORDER BY tanggal DESC, id DESC
                    LIMIT 1
                    """,
                    (student_dict["id"],),
                ).fetchone()
                student_dict["latest_update"] = dict(latest) if latest is not None else None
                result.append(student_dict)
            return result

    def find_students_in_text(self, message: str) -> list[dict[str, Any]]:
        """Find matching students by NIM/NIS, full name, first/last name, or parent name."""
        text = (message or "").strip()
        if not text:
            return []

        text_lower = text.lower()
        tokens = set(re.findall(r"[a-z0-9_-]+", text_lower))

        with self._connect() as conn:
            students = [
                dict(row)
                for row in conn.execute(
                    "SELECT * FROM students ORDER BY nama ASC, id ASC"
                ).fetchall()
            ]

        # Priority 1: Exact NIM/NIS token match
        for student in students:
            nis_lower = student["nis_nrp"].strip().lower()
            if nis_lower and (nis_lower in tokens or _contains_whole_word(text_lower, nis_lower)):
                return [student]

        # Priority 2: Full student name phrase match
        full_matches = [
            student
            for student in students
            if _contains_whole_word(text_lower, student["nama"].strip().lower())
        ]
        if full_matches:
            return full_matches

        # Priority 3: Partial name word or parent name word match
        partial_matches: list[dict[str, Any]] = []
        for student in students:
            student_words = [
                w
                for w in re.findall(r"[a-z0-9]+", student["nama"].lower())
                if len(w) >= 3
            ]
            parent_words = [
                w
                for w in re.findall(r"[a-z0-9]+", student.get("nama_orang_tua", "").lower())
                if len(w) >= 3 and w not in _IGNORED_PARENT_TITLES
            ]
            if any(
                _contains_whole_word(text_lower, word)
                for word in (*student_words, *parent_words)
            ):
                partial_matches.append(student)
        return partial_matches
