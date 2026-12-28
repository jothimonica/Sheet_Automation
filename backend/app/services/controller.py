import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from threading import Event

from backend.app.core.config import OUTPUTS_DIR
from backend.app.schemas.extraction import TrackingResult
from backend.app.services.excel_writer import create_output_copy, write_row_result
from backend.app.services.job_store import JobRecord

EventCallback = Callable[[dict], None]
LookupFn = Callable[[str], TrackingResult]


@dataclass
class BatchProgress:
    """Aggregated progress counts for a sequential batch run."""

    total: int = 0
    processed: int = 0
    success: int = 0
    partial: int = 0
    not_found: int = 0
    mismatch: int = 0
    failed: int = 0
    cancelled: int = 0
    current_row: int | None = None
    current_consignment: str | None = None
    stage: str = "IDLE"
    events: list[dict] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "total": self.total,
            "processed": self.processed,
            "success": self.success,
            "partial": self.partial,
            "not_found": self.not_found,
            "mismatch": self.mismatch,
            "failed": self.failed,
            "cancelled": self.cancelled,
            "current_row": self.current_row,
            "current_consignment": self.current_consignment,
            "stage": self.stage,
        }


def run_batch(
    job: JobRecord,
    lookup_fn: LookupFn,
    output_dir: Path | None = None,
    delay_seconds: float = 0.0,
    cancel_event: Event | None = None,
    on_event: EventCallback | None = None,
) -> tuple[BatchProgress, Path]:
    """Process all consignments in a job sequentially and write validated results to an output copy."""
    base_out = output_dir or OUTPUTS_DIR
    output_path = base_out / f"{job.job_id}_updated.xlsx"
    create_output_copy(job.workbook_path, output_path)

    progress = BatchProgress(total=len(job.items), stage="RUNNING")
    job.state = "RUNNING"

    def emit(event_type: str, message: str, extra: dict | None = None) -> None:
        payload = {
            "job_id": job.job_id,
            "type": event_type,
            "stage": progress.stage,
            "message": message,
            "progress": progress.to_dict(),
        }
        if extra:
            payload.update(extra)
        progress.events.append(payload)
        if on_event is not None:
            on_event(payload)

    emit("job_started", f"Started processing {progress.total} consignment(s).")

    for idx, item in enumerate(job.items):
        if cancel_event is not None and cancel_event.is_set():
            remaining = progress.total - progress.processed
            progress.cancelled = remaining
            progress.stage = "CANCELLED"
            job.state = "CANCELLED"
            emit("job_cancelled", f"Job cancelled. Preserved {progress.processed} processed row(s).")
            return progress, output_path

        progress.current_row = item.row_number
        progress.current_consignment = item.consignment_number
        progress.stage = "PROCESSING"
        emit("row_processing", f"Processing row {item.row_number}: {item.consignment_number}")

        try:
            result = lookup_fn(item.consignment_number)
        except Exception:
            result = TrackingResult(
                requested_consignment=item.consignment_number,
                returned_consignment=None,
                state="FAILED",
                fields={},
                message="Lookup failed due to an unexpected error.",
            )

        if result.state == "SUCCESS":
            write_row_result(output_path, job.mapping, item.row_number, result)
            progress.success += 1
        elif result.state == "PARTIAL":
            write_row_result(output_path, job.mapping, item.row_number, result)
            progress.partial += 1
        elif result.state == "NOT_FOUND":
            progress.not_found += 1
        elif result.state == "MISMATCH":
            progress.mismatch += 1
        else:
            progress.failed += 1

        progress.processed += 1
        emit(
            "row_completed",
            result.message or f"Row {item.row_number} finished with state {result.state}.",
            extra={
                "row_number": item.row_number,
                "consignment": item.consignment_number,
                "row_state": result.state,
                "fields": result.fields,
            },
        )

        if delay_seconds > 0 and idx < len(job.items) - 1:
            time.sleep(delay_seconds)

    progress.stage = "COMPLETED"
    progress.current_row = None
    progress.current_consignment = None
    job.state = "COMPLETED"
    emit("job_completed", f"Completed {progress.processed} of {progress.total} consignment(s).")
    return progress, output_path
