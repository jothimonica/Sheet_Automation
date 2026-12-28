"""Zero-retention FastAPI application for secure spreadsheet web automation."""

from __future__ import annotations

import asyncio
import threading
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Optional

from fastapi import FastAPI, File, Form, Header, HTTPException, Request, Response, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .automation_engine import detect_portal_adapter, run_automation_job
from .excel_engine import (
    build_sample_workbook_bytes,
    inspect_spreadsheet,
    plan_automation_rows,
)
from .security import (
    EphemeralSession,
    EphemeralSessionStore,
    SecurityViolationError,
    ensure_non_privileged_execution,
    is_running_as_admin,
    sanitize_filename,
    validate_spreadsheet_bytes,
    validate_target_url,
)

BASE_DIR = Path(__file__).resolve().parent.parent
MOCK_PORTAL_PATH = BASE_DIR / "mock_dtdc.html"
FRONTEND_DIST_DIR = BASE_DIR / "frontend" / "dist"

store = EphemeralSessionStore()


async def _reaper_loop() -> None:
    while True:
        await asyncio.sleep(60)
        store.purge_expired()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    ensure_non_privileged_execution()
    reaper_task = asyncio.create_task(_reaper_loop())
    try:
        yield
    finally:
        reaper_task.cancel()
        store.wipe_all()


app = FastAPI(
    title="Sheet Automation — Zero-Retention Engine",
    version="1.0.0",
    docs_url=None,
    redoc_url=None,
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://127.0.0.1:5173", "http://localhost:5173"],
    allow_credentials=False,
    allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "X-Session-Token"],
    expose_headers=["Content-Disposition", "X-Output-Filename"],
)


@app.middleware("http")
async def security_headers_middleware(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    if request.url.path.startswith("/api/") and request.url.path != "/api/mock-portal":
        response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
        response.headers["Pragma"] = "no-cache"
    return response


def _require_session(x_session_token: Optional[str]) -> EphemeralSession:
    if not x_session_token:
        raise HTTPException(status_code=401, detail="Missing session token.")
    try:
        return store.get(x_session_token)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


def _mock_origin_from_request(request: Request) -> str:
    return f"{request.url.scheme}://{request.url.netloc}"


class ConnectRequest(BaseModel):
    portal_mode: str = Field(default="live", pattern="^(live|mock)$")
    target_url: str = Field(default="")
    adapter_type: str = Field(default="auto", pattern="^(auto|dtdc|mock_dtdc|universal)$")


class SheetSelectRequest(BaseModel):
    sheet_name: str = Field(min_length=1, max_length=120)


class ConfigureRequest(BaseModel):
    lookup_column: str = Field(min_length=1, max_length=120)
    selected_columns: list[str] = Field(min_length=1)
    field_mapping: dict[str, str] = Field(default_factory=dict)
    fill_mode: str = Field(default="empty_only", pattern="^(empty_only|overwrite)$")
    universal_config: dict[str, Any] = Field(default_factory=dict)


class DownloadRequest(BaseModel):
    wipe_after: bool = False


@app.get("/api/health")
def health_check():
    return {
        "status": "ok",
        "privileged": is_running_as_admin(),
        "zero_retention": True,
        "database": "none",
        "active_sessions": store.active_count(),
    }


@app.get("/api/mock-portal", response_class=HTMLResponse)
def serve_mock_portal():
    if not MOCK_PORTAL_PATH.exists():
        raise HTTPException(status_code=404, detail="Mock portal HTML not found.")
    return HTMLResponse(content=MOCK_PORTAL_PATH.read_text(encoding="utf-8"))


@app.post("/api/session")
def create_session():
    ensure_non_privileged_execution()
    session = store.create()
    return {
        "session_id": session.session_id,
        "zero_retention": True,
        "ttl_seconds": 1200,
    }


@app.post("/api/session/connect")
def connect_website(
    payload: ConnectRequest,
    request: Request,
    x_session_token: Optional[str] = Header(default=None),
):
    session = _require_session(x_session_token)
    mock_origin = _mock_origin_from_request(request)

    try:
        if payload.portal_mode == "mock":
            validated_url = f"{mock_origin}/api/mock-portal"
        else:
            validated_url = validate_target_url(payload.target_url)
    except SecurityViolationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    adapter = detect_portal_adapter(validated_url, payload.portal_mode, payload.adapter_type)
    session.portal_mode = payload.portal_mode
    session.target_url = validated_url
    session.adapter_type = adapter
    return {
        "target_url": validated_url,
        "portal_mode": session.portal_mode,
        "adapter_type": adapter,
    }


@app.post("/api/session/browser/open")
def open_isolated_browser(
    request: Request,
    x_session_token: Optional[str] = Header(default=None),
):
    session = _require_session(x_session_token)
    if not session.target_url:
        raise HTTPException(status_code=400, detail="Connect a website URL first.")

    ensure_non_privileged_execution()
    mock_origin = _mock_origin_from_request(request)

    if session.browser_controller is None:
        from .automation_engine import IsolatedBrowserController

        session.browser_controller = IsolatedBrowserController(allowed_mock_origin=mock_origin)

    try:
        info = session.browser_controller.open_url(session.target_url, headless=False)
        session.browser_open = True
        return {"opened": True, **info}
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Unable to open isolated browser: {exc}") from exc


@app.post("/api/session/browser/inspect")
def inspect_browser_page(x_session_token: Optional[str] = Header(default=None)):
    session = _require_session(x_session_token)
    if session.browser_controller is None:
        return {"open": False, "inputs": [], "buttons": []}
    try:
        return session.browser_controller.inspect_current_page()
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Failed to inspect page: {exc}") from exc


@app.post("/api/session/upload")
async def upload_spreadsheet(
    file: UploadFile = File(...),
    sheet_name: str = Form(default=""),
    x_session_token: Optional[str] = Header(default=None),
):
    session = _require_session(x_session_token)
    safe_name = sanitize_filename(file.filename or "Spreadsheet.xlsx")
    raw_bytes = await file.read()

    try:
        ext = validate_spreadsheet_bytes(safe_name, raw_bytes)
        inspection = inspect_spreadsheet(raw_bytes, ext, requested_sheet=sheet_name)
    except SecurityViolationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Could not read spreadsheet: {exc}") from exc

    session.filename = safe_name
    session.file_ext = ext
    session.raw_bytes = raw_bytes
    session.sheet_names = inspection.sheet_names
    session.selected_sheet = inspection.selected_sheet
    session.headers = inspection.headers
    session.preview_rows = inspection.preview_rows

    return {
        "filename": safe_name,
        "size_bytes": len(raw_bytes),
        "sheet_names": inspection.sheet_names,
        "selected_sheet": inspection.selected_sheet,
        "headers": inspection.headers,
        "total_rows": inspection.total_rows,
        "column_stats": inspection.column_stats,
        "suggested_lookup": inspection.suggested_lookup,
        "suggested_mapping": inspection.suggested_mapping,
        "preview_rows": inspection.preview_rows,
    }


@app.post("/api/session/sample")
def load_sample_spreadsheet(x_session_token: Optional[str] = Header(default=None)):
    session = _require_session(x_session_token)
    raw_bytes = build_sample_workbook_bytes()
    inspection = inspect_spreadsheet(raw_bytes, ".xlsx")

    session.filename = "Sample_Deliveries.xlsx"
    session.file_ext = ".xlsx"
    session.raw_bytes = raw_bytes
    session.sheet_names = inspection.sheet_names
    session.selected_sheet = inspection.selected_sheet
    session.headers = inspection.headers
    session.preview_rows = inspection.preview_rows

    return {
        "filename": session.filename,
        "size_bytes": len(raw_bytes),
        "sheet_names": inspection.sheet_names,
        "selected_sheet": inspection.selected_sheet,
        "headers": inspection.headers,
        "total_rows": inspection.total_rows,
        "column_stats": inspection.column_stats,
        "suggested_lookup": inspection.suggested_lookup,
        "suggested_mapping": inspection.suggested_mapping,
        "preview_rows": inspection.preview_rows,
    }


@app.post("/api/session/sheet")
def select_worksheet(
    payload: SheetSelectRequest,
    x_session_token: Optional[str] = Header(default=None),
):
    session = _require_session(x_session_token)
    if not session.raw_bytes:
        raise HTTPException(status_code=400, detail="No spreadsheet uploaded.")
    try:
        inspection = inspect_spreadsheet(
            session.raw_bytes, session.file_ext, requested_sheet=payload.sheet_name
        )
    except SecurityViolationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    session.selected_sheet = inspection.selected_sheet
    session.headers = inspection.headers
    session.preview_rows = inspection.preview_rows
    return {
        "sheet_names": inspection.sheet_names,
        "selected_sheet": inspection.selected_sheet,
        "headers": inspection.headers,
        "total_rows": inspection.total_rows,
        "column_stats": inspection.column_stats,
        "suggested_lookup": inspection.suggested_lookup,
        "suggested_mapping": inspection.suggested_mapping,
        "preview_rows": inspection.preview_rows,
    }


@app.post("/api/session/configure")
def configure_automation(
    payload: ConfigureRequest,
    x_session_token: Optional[str] = Header(default=None),
):
    session = _require_session(x_session_token)
    if not session.raw_bytes:
        raise HTTPException(status_code=400, detail="Upload a spreadsheet first.")
    try:
        tasks = plan_automation_rows(
            raw_bytes=session.raw_bytes,
            file_ext=session.file_ext,
            sheet_name=session.selected_sheet,
            headers=session.headers,
            lookup_column=payload.lookup_column,
            selected_columns=payload.selected_columns,
            fill_mode=payload.fill_mode,
        )
    except SecurityViolationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    session.lookup_column = payload.lookup_column
    session.selected_columns = payload.selected_columns
    session.field_mapping = payload.field_mapping
    session.fill_mode = payload.fill_mode
    session.universal_config = payload.universal_config

    cells_to_fill = sum(len(t["columns_to_fill"]) for t in tasks)
    return {
        "total_records": len(tasks),
        "cells_to_fill": cells_to_fill,
        "lookup_column": session.lookup_column,
        "selected_columns": session.selected_columns,
    }


@app.post("/api/session/run")
def start_automation(
    request: Request,
    x_session_token: Optional[str] = Header(default=None),
):
    session = _require_session(x_session_token)
    if not session.target_url:
        raise HTTPException(status_code=400, detail="Website not connected.")
    if not session.raw_bytes or not session.lookup_column or not session.selected_columns:
        raise HTTPException(status_code=400, detail="Spreadsheet and column mapping must be configured first.")
    if session.job_status == "running":
        raise HTTPException(status_code=409, detail="Automation is already running.")

    session.cancel_requested = False
    mock_origin = _mock_origin_from_request(request)
    worker = threading.Thread(
        target=run_automation_job,
        args=(session, mock_origin),
        daemon=True,
    )
    worker.start()
    return {"started": True, "job_status": "running"}


@app.get("/api/session/status")
def get_job_status(x_session_token: Optional[str] = Header(default=None)):
    session = _require_session(x_session_token)
    return {
        "job_status": session.job_status,
        "pause_reason": session.pause_reason,
        "processed_count": session.processed_count,
        "total_count": session.total_count,
        "updated_count": session.updated_count,
        "review_count": session.review_count,
        "failed_count": session.failed_count,
        "current_record": session.current_record,
        "output_filename": session.output_filename,
        "error_message": session.error_message,
        "results": session.results if session.job_status in {"completed", "failed", "cancelled"} else session.results[-10:],
    }


@app.post("/api/session/resume")
def resume_paused_job(x_session_token: Optional[str] = Header(default=None)):
    session = _require_session(x_session_token)
    if session.human_continue_event is not None:
        session.human_continue_event.set()
    return {"resumed": True}


@app.post("/api/session/cancel")
def cancel_running_job(x_session_token: Optional[str] = Header(default=None)):
    session = _require_session(x_session_token)
    session.cancel_requested = True
    if session.human_continue_event is not None:
        session.human_continue_event.set()
    return {"cancelled": True}


@app.post("/api/session/download")
def download_updated_file(
    payload: DownloadRequest,
    x_session_token: Optional[str] = Header(default=None),
):
    session = _require_session(x_session_token)
    if not session.output_bytes:
        raise HTTPException(status_code=404, detail="No completed spreadsheet ready for download.")

    data = session.output_bytes
    filename = session.output_filename or "Updated_Sheet.xlsx"
    mime = session.output_content_type or "application/octet-stream"

    if payload.wipe_after:
        store.wipe(session.session_id)

    return Response(
        content=data,
        media_type=mime,
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "X-Output-Filename": filename,
        },
    )


@app.delete("/api/session")
def wipe_session(x_session_token: Optional[str] = Header(default=None)):
    if not x_session_token:
        return {"wiped": False}
    wiped = store.wipe(x_session_token)
    return {"wiped": wiped}


if FRONTEND_DIST_DIR.exists():
    assets_dir = FRONTEND_DIST_DIR / "assets"
    if assets_dir.exists():
        app.mount("/assets", StaticFiles(directory=assets_dir), name="assets")

    @app.get("/{full_path:path}")
    def serve_spa(full_path: str):
        if full_path.startswith("api/"):
            return JSONResponse({"detail": "Not found"}, status_code=404)
        candidate = (FRONTEND_DIST_DIR / full_path).resolve()
        if full_path and candidate.is_file() and str(candidate).startswith(str(FRONTEND_DIST_DIR.resolve())):
            return FileResponse(candidate)
        return FileResponse(FRONTEND_DIST_DIR / "index.html")
