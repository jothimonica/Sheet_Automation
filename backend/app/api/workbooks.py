from pathlib import Path
from uuid import uuid4

from fastapi import APIRouter, File, HTTPException, UploadFile, status

from backend.app.core.config import MAX_UPLOAD_BYTES, UPLOADS_DIR
from backend.app.schemas.workbook import WorkbookUploadResponse
from backend.app.services.excel_reader import (
    inspect_workbook,
    sanitize_display_filename,
    validate_xlsx_bytes,
)

router = APIRouter(prefix="/api/workbooks", tags=["workbooks"])


@router.post("/upload", response_model=WorkbookUploadResponse)
async def upload_workbook(file: UploadFile = File(...)) -> WorkbookUploadResponse:
    """Validate, store securely, and inspect an uploaded .xlsx workbook."""
    display_name = sanitize_display_filename(file.filename)
    if not display_name.lower().endswith(".xlsx"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Only .xlsx workbooks are supported.",
        )

    content = await file.read(MAX_UPLOAD_BYTES + 1)
    if len(content) > MAX_UPLOAD_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail=f"File exceeds the {MAX_UPLOAD_BYTES // (1024 * 1024)} MB size limit.",
        )

    try:
        validate_xlsx_bytes(content, MAX_UPLOAD_BYTES)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
    workbook_id = uuid4().hex
    dest_path: Path = UPLOADS_DIR / f"{workbook_id}.xlsx"

    try:
        dest_path.write_bytes(content)
        return inspect_workbook(
            path=dest_path,
            workbook_id=workbook_id,
            display_filename=display_name,
            size_bytes=len(content),
        )
    except ValueError as exc:
        dest_path.unlink(missing_ok=True)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc
    except Exception as exc:
        dest_path.unlink(missing_ok=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to process uploaded workbook.",
        ) from exc
