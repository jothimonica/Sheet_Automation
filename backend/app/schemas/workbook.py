from pydantic import BaseModel


class ColumnInfo(BaseModel):
    """Metadata for a single worksheet column."""

    index: int
    letter: str
    header: str


class WorkbookRow(BaseModel):
    """A single preview row with its 1-based Excel row number."""

    row_number: int
    values: list[str]


class SheetPreview(BaseModel):
    """Inspection summary and sample rows for a single worksheet."""

    name: str
    total_rows: int
    header_row: int
    columns: list[ColumnInfo]
    rows: list[WorkbookRow]


class WorkbookUploadResponse(BaseModel):
    """Response returned after validating and inspecting an uploaded .xlsx file."""

    workbook_id: str
    filename: str
    size_bytes: int
    sheets: list[SheetPreview]
