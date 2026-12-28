from dataclasses import dataclass, field
from pathlib import Path
from uuid import uuid4

from backend.app.core.config import UPLOADS_DIR
from backend.app.schemas.job import (
    ColumnMapping,
    ConsignmentRowItem,
    JobState,
    JobSummaryResponse,
)
from backend.app.services.excel_reader import extract_consignment_rows


@dataclass
class JobRecord:
    """In-memory state for a single sheet-automation job."""

    job_id: str
    workbook_id: str
    workbook_path: Path
    mapping: ColumnMapping
    items: list[ConsignmentRowItem] = field(default_factory=list)
    blank_rows: int = 0
    duplicate_count: int = 0
    state: JobState = "CREATED"
    tracking_url: str | None = None

    def to_summary(self) -> JobSummaryResponse:
        return JobSummaryResponse(
            job_id=self.job_id,
            workbook_id=self.workbook_id,
            state=self.state,
            mapping=self.mapping,
            total_consignments=len(self.items),
            blank_rows=self.blank_rows,
            duplicate_count=self.duplicate_count,
            tracking_url=self.tracking_url,
        )


_JOBS: dict[str, JobRecord] = {}


def create_job(
    workbook_id: str,
    mapping: ColumnMapping,
    uploads_dir: Path | None = None,
) -> JobRecord:
    """Validate workbook and column mapping, extract rows, and persist job state."""
    base_uploads = uploads_dir or UPLOADS_DIR
    workbook_path = base_uploads / f"{workbook_id}.xlsx"
    if not workbook_path.is_file():
        raise FileNotFoundError(f"Workbook '{workbook_id}' not found.")

    items, blank_rows, duplicate_count = extract_consignment_rows(
        path=workbook_path,
        sheet_name=mapping.sheet_name,
        consignment_column=mapping.consignment_column,
        destination_columns=dict(mapping.destination_columns),
    )

    job_id = uuid4().hex
    record = JobRecord(
        job_id=job_id,
        workbook_id=workbook_id,
        workbook_path=workbook_path,
        mapping=mapping,
        items=items,
        blank_rows=blank_rows,
        duplicate_count=duplicate_count,
        state="CREATED",
    )
    _JOBS[job_id] = record
    return record


def get_job(job_id: str) -> JobRecord | None:
    """Return a persisted job record by ID, or None if not found."""
    return _JOBS.get(job_id)
