from typing import Literal

from pydantic import BaseModel, Field

RecordState = Literal[
    "PENDING",
    "PROCESSING",
    "SUCCESS",
    "NOT_FOUND",
    "PARTIAL",
    "MISMATCH",
    "AUTH_REQUIRED",
    "RETRYABLE_ERROR",
    "FAILED",
    "CANCELLED",
]


class TrackingSelectors(BaseModel):
    """CSS selectors used to interact with the courier tracking page.

    TODO: Confirm exact production courier selectors with the user (Section 15).
    """

    input_selector: str = "#consignment-input"
    submit_selector: str = "#track-btn"
    result_selector: str = "#result-card"
    consignment_selector: str = "#result-consignment"
    status_selector: str = "#result-status"
    delivery_date_selector: str = "#result-date"
    location_selector: str | None = "#result-location"
    remarks_selector: str | None = "#result-remarks"
    not_found_selector: str | None = "#not-found"


class TrackingResult(BaseModel):
    """Structured and validated extraction result for a single consignment."""

    requested_consignment: str
    returned_consignment: str | None = None
    state: RecordState
    fields: dict[str, str] = Field(default_factory=dict)
    message: str = ""
