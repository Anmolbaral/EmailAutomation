from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse

from src.api.routes import router

app = FastAPI(title="Email Triage API")
app.include_router(router, prefix="/api", tags=["api"])

STATIC_DIR = Path(__file__).resolve().parent.parent / "static"
INDEX_HTML = STATIC_DIR / "index.html"


@app.get("/")
async def serve_pwa() -> FileResponse:
    """Serve the PWA at root."""
    return FileResponse(INDEX_HTML, media_type="text/html")


@app.get("/manifest.json")
async def serve_manifest() -> FileResponse:
    """Serve PWA manifest."""
    return FileResponse(STATIC_DIR / "manifest.json", media_type="application/json")
