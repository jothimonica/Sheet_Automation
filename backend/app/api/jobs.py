from fastapi import APIRouter, HTTPException, WebSocket, WebSocketDisconnect, status
from fastapi.responses import FileResponse

from backend.app.core.config import OUTPUTS_DIR
from backend.app.schemas.job import (
    JobCreateRequest,
    JobSummaryResponse,
    LoginStatusResponse,
    StartLoginRequest,
)
from backend.app.services.browser_service import (
    close_job_browser_session,
    get_job_browser_session,
    open_job_browser_for_login,
)
from backend.app.services.job_store import create_job, get_job
from backend.app.services.url_security import validate_tracking_url
from backend.app.services.ws_manager import ws_manager

router = APIRouter(prefix="/api/jobs", tags=["jobs"])


@router.post("", response_model=JobSummaryResponse, status_code=status.HTTP_201_CREATED)
def create_tracking_job(payload: JobCreateRequest) -> JobSummaryResponse:
    """Validate column mapping for an uploaded workbook and persist the job."""
    try:
        record = create_job(workbook_id=payload.workbook_id, mapping=payload.mapping)
        return record.to_summary()
    except FileNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc


@router.get("/{job_id}", response_model=JobSummaryResponse)
def get_tracking_job(job_id: str) -> JobSummaryResponse:
    """Retrieve a persisted job and its validated column mapping."""
    record = get_job(job_id)
    if record is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Job '{job_id}' not found.",
        )
    return record.to_summary()


@router.post("/{job_id}/login/start", response_model=LoginStatusResponse)
def start_manual_login(job_id: str, payload: StartLoginRequest) -> LoginStatusResponse:
    """Validate approved HTTPS URL and open visible Chromium for manual user login."""
    record = get_job(job_id)
    if record is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Job '{job_id}' not found.",
        )

    try:
        validated_url = validate_tracking_url(payload.tracking_url)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    try:
        current_url = open_job_browser_for_login(job_id=job_id, tracking_url=validated_url)
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Failed to open tracking website in browser.",
        ) from exc

    record.tracking_url = validated_url
    record.state = "AWAITING_LOGIN"

    return LoginStatusResponse(
        job_id=job_id,
        state=record.state,
        tracking_url=validated_url,
        current_url=current_url,
        message="Visible browser opened. Please complete login and OTP directly in the browser.",
    )


@router.post("/{job_id}/login/confirm", response_model=LoginStatusResponse)
def confirm_manual_login(job_id: str) -> LoginStatusResponse:
    """Confirm that the user has completed manual login in the visible browser."""
    record = get_job(job_id)
    if record is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Job '{job_id}' not found.",
        )

    session = get_job_browser_session(job_id)
    if session is None or session.page is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No active browser session for this job. Open the login browser first.",
        )

    record.state = "AUTHENTICATED"
    return LoginStatusResponse(
        job_id=job_id,
        state=record.state,
        tracking_url=record.tracking_url or "",
        current_url=session.page.url,
        message="Manual login confirmed. Browser session is ready for tracking.",
    )


@router.websocket("/ws/{job_id}")
async def job_status_websocket(websocket: WebSocket, job_id: str) -> None:
    """Stream job-scoped live status updates to the React dashboard."""
    record = get_job(job_id)
    if record is None:
        await websocket.close(code=1008)
        return

    await ws_manager.connect(job_id, websocket)
    try:
        await websocket.send_json(
            {
                "job_id": job_id,
                "type": "snapshot",
                "state": record.state,
                "total_consignments": len(record.items),
            }
        )
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        ws_manager.disconnect(job_id, websocket)


@router.get("/{job_id}/download")
def download_updated_workbook(job_id: str) -> FileResponse:
    """Download the job-scoped updated .xlsx workbook copy."""
    record = get_job(job_id)
    if record is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Job '{job_id}' not found.",
        )

    base_dir = OUTPUTS_DIR.resolve()
    output_path = (base_dir / f"{job_id}_updated.xlsx").resolve()
    if output_path.parent != base_dir or not output_path.is_file():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Updated workbook is not available yet for this job.",
        )

    return FileResponse(
        path=output_path,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        filename=f"sheet_automation_{job_id[:8]}_updated.xlsx",
    )


@router.delete("/{job_id}/cleanup")
def cleanup_job_resources(job_id: str) -> dict[str, str]:
    """Close any active browser session and remove temporary output workbook for a job."""
    record = get_job(job_id)
    if record is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Job '{job_id}' not found.",
        )

    close_job_browser_session(job_id)
    output_path = OUTPUTS_DIR / f"{job_id}_updated.xlsx"
    output_path.unlink(missing_ok=True)
    return {"job_id": job_id, "status": "cleaned"}
