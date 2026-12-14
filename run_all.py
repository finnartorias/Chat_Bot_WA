import threading

import uvicorn

from config import get_settings
import main
from wa_bot import run_whatsapp_bot


def start_portal_server(port: int) -> threading.Thread:
    """Start the FastAPI Denkes portal in a background daemon thread."""

    def _serve() -> None:
        uvicorn.run(main.app, host="0.0.0.0", port=port, log_level="warning")

    thread = threading.Thread(target=_serve, daemon=True)
    thread.start()
    return thread


if __name__ == "__main__":
    settings = get_settings()
    start_portal_server(settings.port)
    print(f"\n[Portal Denkes] Buka di browser: http://localhost:{settings.port}/denkes")
    print(f"[Swagger API]   Buka di browser: http://localhost:{settings.port}/docs")
    run_whatsapp_bot(db=main.db, ai_service=main.ai_service)
