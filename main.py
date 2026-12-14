import asyncio
import csv
import io
import logging
from typing import Any

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import HTMLResponse, Response
from pydantic import BaseModel, Field

from ai_service import GeminiChatService
from config import get_settings
from database import DenkesDatabase
from denkes_ui import render_denkes_portal_html
from whatsapp_service import read_wa_status

logging.basicConfig(level=logging.WARNING)
for _noisy in ("httpx", "httpx2", "httpcore"):
    logging.getLogger(_noisy).setLevel(logging.WARNING)
logger = logging.getLogger(__name__)

app = FastAPI(title="Chatbot WhatsApp Kesehatan Denkes (Gemini)")
db = DenkesDatabase(get_settings().denkes_db_path)
db.init_db(seed=True)
ai_service = GeminiChatService(db=db)


class TestChatRequest(BaseModel):
    sender: str = Field(default="test-user", min_length=1)
    message: str = Field(..., min_length=1)


class TestChatResponse(BaseModel):
    sender: str
    reply: str


class CreateStudentRequest(BaseModel):
    nis_nrp: str = Field(..., min_length=1)
    nama: str = Field(..., min_length=1)
    tanggal_lahir: str = ""
    barak_kamar: str = ""
    nama_orang_tua: str = ""


class CreateHealthUpdateRequest(BaseModel):
    student_id: int
    tanggal: str = ""
    status_kesehatan: str = Field(..., min_length=1)
    suhu_tubuh: str = ""
    keluhan: str = ""
    tindakan_medis: str = ""
    catatan_denkes: str = ""
    petugas: str = ""


@app.get("/")
async def health_check() -> dict[str, Any]:
    """Return server health, Denkes portal path, and WhatsApp QR session status."""
    settings = get_settings()
    return {
        "status": "ok",
        "service": "Chatbot WhatsApp Kesehatan Denkes (Gemini)",
        "gemini_model": settings.gemini_model,
        "gemini_configured": settings.has_gemini_config,
        "whatsapp_mode": "neonize-qr (tanpa Meta Developer)",
        "whatsapp_session_exists": settings.has_whatsapp_session,
        "wa_safe_mode": settings.wa_safe_mode,
        "denkes_portal": "/denkes",
    }


@app.get("/denkes", response_class=HTMLResponse)
async def denkes_portal() -> HTMLResponse:
    """Serve the Denkes daily health update portal and parent chat simulator."""
    return HTMLResponse(content=render_denkes_portal_html())


@app.get("/api/wa-status")
def get_wa_status() -> dict[str, str]:
    """Return current WhatsApp QR / connection status for the web portal."""
    return read_wa_status()


@app.get("/api/students")
def list_students() -> dict[str, Any]:
    """List all students with their latest Denkes health update."""
    return {"students": db.list_students_with_latest_update()}


@app.post("/api/students", status_code=201)
def create_student(body: CreateStudentRequest) -> dict[str, Any]:
    """Register a new student record for Denkes health tracking."""
    try:
        return db.add_student(
            nis_nrp=body.nis_nrp,
            nama=body.nama,
            tanggal_lahir=body.tanggal_lahir,
            barak_kamar=body.barak_kamar,
            nama_orang_tua=body.nama_orang_tua,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.delete("/api/students/{student_id}")
def delete_student(student_id: int) -> dict[str, Any]:
    """Delete a student record and its associated health updates."""
    try:
        deleted = db.delete_student(student_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {"status": "deleted", "student": deleted}


@app.post("/api/health-updates", status_code=201)
def create_health_update(body: CreateHealthUpdateRequest) -> dict[str, Any]:
    """Record a daily Denkes health update for a student."""
    try:
        return db.add_health_update(
            student_id=body.student_id,
            tanggal=body.tanggal,
            status_kesehatan=body.status_kesehatan,
            suhu_tubuh=body.suhu_tubuh,
            keluhan=body.keluhan,
            tindakan_medis=body.tindakan_medis,
            catatan_denkes=body.catatan_denkes,
            petugas=body.petugas,
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.delete("/api/health-updates/{update_id}")
def delete_health_update(update_id: int) -> dict[str, Any]:
    """Delete a single Denkes daily health update record."""
    try:
        deleted = db.delete_health_update(update_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {"status": "deleted", "update": deleted}


@app.get("/api/health-updates")
def list_health_updates(
    tanggal: str | None = Query(default=None),
    start_date: str | None = Query(default=None),
    end_date: str | None = Query(default=None),
) -> dict[str, Any]:
    """List Denkes health updates filtered by date or date range."""
    try:
        rows = db.list_health_updates_by_date(
            tanggal=tanggal,
            start_date=start_date,
            end_date=end_date,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"updates": rows}


@app.get("/api/health-updates/export")
def export_health_updates_csv(
    tanggal: str | None = Query(default=None),
    start_date: str | None = Query(default=None),
    end_date: str | None = Query(default=None),
) -> Response:
    """Export Denkes daily health updates as an Excel-compatible UTF-8 BOM CSV."""
    try:
        rows = db.list_health_updates_by_date(
            tanggal=tanggal,
            start_date=start_date,
            end_date=end_date,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    buf = io.StringIO()
    buf.write("\ufeff")
    writer = csv.writer(buf)
    writer.writerow(
        [
            "Tanggal",
            "NIM/NIS",
            "Nama Siswa",
            "Barak/Kamar",
            "Nama Orang Tua",
            "Status Kesehatan",
            "Suhu Tubuh",
            "Keluhan",
            "Tindakan Medis",
            "Catatan Denkes",
            "Petugas Denkes",
            "Waktu Input",
        ]
    )
    for row in rows:
        writer.writerow(
            [
                row.get("tanggal", ""),
                row.get("nis_nrp", ""),
                row.get("nama", ""),
                row.get("barak_kamar", ""),
                row.get("nama_orang_tua", ""),
                row.get("status_kesehatan", ""),
                row.get("suhu_tubuh", ""),
                row.get("keluhan", ""),
                row.get("tindakan_medis", ""),
                row.get("catatan_denkes", ""),
                row.get("petugas", ""),
                row.get("created_at", ""),
            ]
        )

    def _safe_label(raw: str) -> str:
        return raw.strip().replace("/", "-")

    if tanggal and tanggal.strip():
        label = _safe_label(tanggal)
    elif start_date and start_date.strip() and end_date and end_date.strip():
        label = f"{_safe_label(start_date)}_sd_{_safe_label(end_date)}"
    elif start_date and start_date.strip():
        label = f"mulai_{_safe_label(start_date)}"
    elif end_date and end_date.strip():
        label = f"sampai_{_safe_label(end_date)}"
    else:
        label = "semua"

    return Response(
        content=buf.getvalue().encode("utf-8"),
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="laporan-denkes-{label}.csv"'
        },
    )


@app.post("/test-chat", response_model=TestChatResponse)
async def test_chat(body: TestChatRequest) -> TestChatResponse:
    """Local endpoint to test the Denkes chatbot via Swagger UI or portal."""
    reply = await asyncio.to_thread(
        ai_service.generate_reply, body.sender, body.message
    )
    return TestChatResponse(sender=body.sender, reply=reply)
