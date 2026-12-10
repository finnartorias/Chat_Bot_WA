import asyncio
import logging
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

from ai_service import GeminiChatService
from config import get_settings
from database import DenkesDatabase
from denkes_ui import render_denkes_portal_html
from whatsapp_service import read_wa_status

logging.basicConfig(level=logging.INFO)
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
async def get_wa_status() -> dict[str, str]:
    """Return current WhatsApp QR / connection status for the web portal."""
    return read_wa_status()


@app.get("/api/students")
async def list_students() -> dict[str, Any]:
    """List all students with their latest Denkes health update."""
    return {"students": db.list_students_with_latest_update()}


@app.post("/api/students", status_code=201)
async def create_student(body: CreateStudentRequest) -> dict[str, Any]:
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


@app.post("/api/health-updates", status_code=201)
async def create_health_update(body: CreateHealthUpdateRequest) -> dict[str, Any]:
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


@app.post("/test-chat", response_model=TestChatResponse)
async def test_chat(body: TestChatRequest) -> TestChatResponse:
    """Local endpoint to test the Denkes chatbot via Swagger UI or portal."""
    reply = await asyncio.to_thread(
        ai_service.generate_reply, body.sender, body.message
    )
    return TestChatResponse(sender=body.sender, reply=reply)
