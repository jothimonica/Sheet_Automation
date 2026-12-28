from typing import Literal

from pydantic import BaseModel, Field

TRACKING_FIELD_KEYS = ("status", "delivery_date", "location", "remarks")
TrackingFieldKey = Literal["status", "delivery_date", "location", "remarks"]

JobState = Literal[
    "CREATED",
    "READY",
    "AWAITING_LOGIN",
    "AUTHENTICATED",
    "RUNNING",
    "PAUSED_AUTH",
    "COMPLETED",
    "CANCELLED",
    "FAILED",
]


class ColumnMapping(BaseModel):
    """User-confirmed worksheet, consignment column, and destination field mappings."""

    sheet_name: str = Field(min_length=1)
    consignment_column: int = Field(ge=1)
    destination_columns: dict[TrackingFieldKey, int]


class JobCreateRequest(BaseModel):
    """Request payload to create a tracking job with validated column mappings."""

    workbook_id: str = Field(pattern=r"^[a-f0-9]{32}$")
    mapping: ColumnMapping


class ConsignmentRowItem(BaseModel):
    """A single consignment row extracted from the source worksheet."""

    row_number: int
    consignment_number: str


class JobSummaryResponse(BaseModel):
    """Persisted job state and mapping summary."""

    job_id: str
    workbook_id: str
    state: JobState
    mapping: ColumnMapping
    total_consignments: int
    blank_rows: int
    duplicate_count: int
    tracking_url: str | None = None


class StartLoginRequest(BaseModel):
    """Request to launch visible Chromium to an approved courier URL for manual login."""

    tracking_url: str = Field(min_length=8)


class LoginStatusResponse(BaseModel):
    """Status returned after launching or confirming manual browser login."""

    job_id: str
    state: JobState
    tracking_url: str
    current_url: str | None = None
    message: str
