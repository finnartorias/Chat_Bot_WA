from contextlib import contextmanager
from datetime import date, datetime, timezone
import os
import re
import sqlite3
import threading
import time
from typing import Any, Iterator

_STUDENTS_CACHE_TTL_SECONDS = 5.0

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
        self._cache_lock = threading.Lock()
        self._students_cache: tuple[float, list[dict[str, Any]]] | None = None

    def _invalidate_students_cache(self) -> None:
        with self._cache_lock:
            self._students_cache = None

    def _get_cached_students(self) -> list[dict[str, Any]]:
        now = time.monotonic()
        with self._cache_lock:
            if (
                self._students_cache is not None
                and (now - self._students_cache[0]) < _STUDENTS_CACHE_TTL_SECONDS
            ):
                return [dict(row) for row in self._students_cache[1]]

        with self._connect() as conn:
            rows = [
                dict(row)
                for row in conn.execute(
                    "SELECT * FROM students ORDER BY nama ASC, id ASC"
                ).fetchall()
            ]
        with self._cache_lock:
            self._students_cache = (time.monotonic(), rows)
        return [dict(row) for row in rows]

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
        parent_dir = os.path.dirname(self.db_path)
        if parent_dir:
            os.makedirs(parent_dir, exist_ok=True)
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
            conn.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_students_nis_lower
                ON students (LOWER(nis_nrp))
                """
            )
            conn.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_health_updates_student_date
                ON health_updates (student_id, tanggal DESC, id DESC)
                """
            )
            conn.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_health_updates_tanggal
                ON health_updates (tanggal DESC)
                """
            )
            self._invalidate_students_cache()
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
            self._invalidate_students_cache()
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

    def _delete_by_id(
        self,
        table: str,
        record_id: int,
        missing_label: str,
    ) -> dict[str, Any]:
        if table not in {"students", "health_updates"}:
            raise ValueError(f"Tabel tidak dikenal: {table}")
        with self._connect() as conn:
            row = conn.execute(
                f"DELETE FROM {table} WHERE id = ? RETURNING *", (record_id,)
            ).fetchone()
        if row is None:
            raise LookupError(f"{missing_label} dengan id {record_id} tidak ditemukan.")
        return dict(row)

    def delete_student(self, student_id: int) -> dict[str, Any]:
        """Delete a student and cascade-delete all of their health updates."""
        deleted = self._delete_by_id("students", student_id, "Siswa")
        self._invalidate_students_cache()
        return deleted

    def delete_health_update(self, update_id: int) -> dict[str, Any]:
        """Delete a single Denkes daily health update by ID."""
        return self._delete_by_id(
            "health_updates", update_id, "Catatan kesehatan"
        )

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
        """List all students along with their latest health update in one query."""
        with self._connect() as conn:
            rows = conn.execute(
                """
                WITH ranked_updates AS (
                    SELECT
                        id AS u_id,
                        student_id AS u_student_id,
                        tanggal AS u_tanggal,
                        status_kesehatan AS u_status_kesehatan,
                        suhu_tubuh AS u_suhu_tubuh,
                        keluhan AS u_keluhan,
                        tindakan_medis AS u_tindakan_medis,
                        catatan_denkes AS u_catatan_denkes,
                        petugas AS u_petugas,
                        created_at AS u_created_at,
                        ROW_NUMBER() OVER (
                            PARTITION BY student_id
                            ORDER BY tanggal DESC, id DESC
                        ) AS rn
                    FROM health_updates
                )
                SELECT
                    s.id,
                    s.nis_nrp,
                    s.nama,
                    s.tanggal_lahir,
                    s.barak_kamar,
                    s.nama_orang_tua,
                    s.created_at,
                    r.u_id,
                    r.u_student_id,
                    r.u_tanggal,
                    r.u_status_kesehatan,
                    r.u_suhu_tubuh,
                    r.u_keluhan,
                    r.u_tindakan_medis,
                    r.u_catatan_denkes,
                    r.u_petugas,
                    r.u_created_at
                FROM students s
                LEFT JOIN ranked_updates r
                    ON r.u_student_id = s.id AND r.rn = 1
                ORDER BY s.nama ASC, s.id ASC
                """
            ).fetchall()

        result: list[dict[str, Any]] = []
        for row in rows:
            latest_update = None
            if row["u_id"] is not None:
                latest_update = {
                    "id": row["u_id"],
                    "student_id": row["u_student_id"],
                    "tanggal": row["u_tanggal"],
                    "status_kesehatan": row["u_status_kesehatan"],
                    "suhu_tubuh": row["u_suhu_tubuh"],
                    "keluhan": row["u_keluhan"],
                    "tindakan_medis": row["u_tindakan_medis"],
                    "catatan_denkes": row["u_catatan_denkes"],
                    "petugas": row["u_petugas"],
                    "created_at": row["u_created_at"],
                }
            result.append(
                {
                    "id": row["id"],
                    "nis_nrp": row["nis_nrp"],
                    "nama": row["nama"],
                    "tanggal_lahir": row["tanggal_lahir"],
                    "barak_kamar": row["barak_kamar"],
                    "nama_orang_tua": row["nama_orang_tua"],
                    "created_at": row["created_at"],
                    "latest_update": latest_update,
                }
            )
        return result

    def find_students_in_text(self, message: str) -> list[dict[str, Any]]:
        """Find matching students by NIM/NIS, full name, first/last name, or parent name."""
        text = (message or "").strip()
        if not text:
            return []

        text_lower = text.lower()
        tokens = set(re.findall(r"[a-z0-9_-]+", text_lower))
        students = self._get_cached_students()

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

    def list_health_updates_by_date(
        self,
        tanggal: str | None = None,
        start_date: str | None = None,
        end_date: str | None = None,
    ) -> list[dict[str, Any]]:
        """List Denkes health updates joined with student info, optionally filtered by date."""
        def _clean_date(raw: str | None) -> str | None:
            if raw is None or not raw.strip():
                return None
            normalized = normalize_birth_date(raw)
            if not normalized:
                raise ValueError(
                    "Format tanggal filter tidak valid. Gunakan YYYY-MM-DD atau DD-MM-YYYY."
                )
            return normalized

        norm_tanggal = _clean_date(tanggal)
        norm_start = _clean_date(start_date)
        norm_end = _clean_date(end_date)

        where_clauses: list[str] = []
        params: list[str] = []
        if norm_tanggal:
            where_clauses.append("h.tanggal = ?")
            params.append(norm_tanggal)
        if norm_start:
            where_clauses.append("h.tanggal >= ?")
            params.append(norm_start)
        if norm_end:
            where_clauses.append("h.tanggal <= ?")
            params.append(norm_end)

        where_sql = f"WHERE {' AND '.join(where_clauses)}" if where_clauses else ""

        with self._connect() as conn:
            rows = conn.execute(
                f"""
                SELECT
                    h.id,
                    h.student_id,
                    h.tanggal,
                    s.nis_nrp,
                    s.nama,
                    s.barak_kamar,
                    s.nama_orang_tua,
                    h.status_kesehatan,
                    h.suhu_tubuh,
                    h.keluhan,
                    h.tindakan_medis,
                    h.catatan_denkes,
                    h.petugas,
                    h.created_at
                FROM health_updates h
                JOIN students s ON h.student_id = s.id
                {where_sql}
                ORDER BY h.tanggal DESC, s.nama ASC, h.id DESC
                """,
                params,
            ).fetchall()
            return [dict(row) for row in rows]
