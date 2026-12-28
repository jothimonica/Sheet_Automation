from pathlib import Path
from typing import Any

import openpyxl
from openpyxl.utils import get_column_letter

from backend.app.core.config import PREVIEW_ROW_LIMIT
from backend.app.schemas.job import ConsignmentRowItem
from backend.app.schemas.workbook import (
    ColumnInfo,
    SheetPreview,
    WorkbookRow,
    WorkbookUploadResponse,
)

ZIP_MAGIC = b"PK\x03\x04"


def sanitize_display_filename(raw_name: str | None) -> str:
    """Extract a safe basename for display without any directory components."""
    if not raw_name:
        return "workbook.xlsx"
    # Strip both Windows and POSIX path separators
    name = raw_name.replace("\\", "/").split("/")[-1].strip()
    return name or "workbook.xlsx"


def validate_xlsx_bytes(content: bytes, max_bytes: int) -> None:
    """Validate non-empty size limit and OOXML/ZIP file signature."""
    if not content:
        raise ValueError("Uploaded file is empty.")
    if len(content) > max_bytes:
        raise ValueError(f"File exceeds the {max_bytes // (1024 * 1024)} MB size limit.")
    if not content.startswith(ZIP_MAGIC):
        raise ValueError("Invalid .xlsx file format.")


def _cell_to_str(value: Any) -> str:
    if value is None:
        return ""
    return str(value).strip()


def inspect_workbook(
    path: Path,
    workbook_id: str,
    display_filename: str,
    size_bytes: int,
    max_preview_rows: int = PREVIEW_ROW_LIMIT,
) -> WorkbookUploadResponse:
    """Open an .xlsx workbook with OpenPyXL and extract sheet metadata and sample rows."""
    try:
        wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    except Exception as exc:
        raise ValueError("Could not read .xlsx workbook. Ensure it is a valid Excel file.") from exc

    try:
        if not wb.sheetnames:
            raise ValueError("Workbook contains no worksheets.")

        sheets: list[SheetPreview] = []
        for sheet_name in wb.sheetnames:
            ws = wb[sheet_name]
            rows_iter = ws.iter_rows(values_only=True)

            header_values = next(rows_iter, None)
            if header_values is None:
                sheets.append(
                    SheetPreview(
                        name=sheet_name,
                        total_rows=0,
                        header_row=1,
                        columns=[],
                        rows=[],
                    )
                )
                continue

            col_count = len(header_values)
            columns = [
                ColumnInfo(
                    index=idx + 1,
                    letter=get_column_letter(idx + 1),
                    header=_cell_to_str(val) or f"Column {get_column_letter(idx + 1)}",
                )
                for idx, val in enumerate(header_values)
            ]

            preview_rows: list[WorkbookRow] = []
            total_data_rows = 0

            for row_offset, row_vals in enumerate(rows_iter, start=2):
                total_data_rows += 1
                if len(preview_rows) < max_preview_rows:
                    padded = [
                        _cell_to_str(row_vals[i]) if i < len(row_vals) else ""
                        for i in range(col_count)
                    ]
                    preview_rows.append(
                        WorkbookRow(row_number=row_offset, values=padded)
                    )

            sheets.append(
                SheetPreview(
                    name=sheet_name,
                    total_rows=total_data_rows + 1,
                    header_row=1,
                    columns=columns,
                    rows=preview_rows,
                )
            )

        return WorkbookUploadResponse(
            workbook_id=workbook_id,
            filename=display_filename,
            size_bytes=size_bytes,
            sheets=sheets,
        )
    finally:
        wb.close()


def extract_consignment_rows(
    path: Path,
    sheet_name: str,
    consignment_column: int,
    destination_columns: dict[str, int],
) -> tuple[list[ConsignmentRowItem], int, int]:
    """Validate sheet/column bounds and extract consignment values with original row numbers.

    Returns (items, blank_rows, duplicate_count).
    """
    if not destination_columns:
        raise ValueError("At least one destination column must be mapped.")

    target_cols = list(destination_columns.values())
    if consignment_column in target_cols:
        raise ValueError("Consignment column cannot also be a destination column.")
    if len(set(target_cols)) != len(target_cols):
        raise ValueError("Each destination field must map to a distinct column.")

    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    try:
        if sheet_name not in wb.sheetnames:
            raise ValueError(f"Worksheet '{sheet_name}' not found in workbook.")

        ws = wb[sheet_name]
        rows_iter = ws.iter_rows(values_only=True)
        header_row = next(rows_iter, None)
        if header_row is None:
            raise ValueError(f"Worksheet '{sheet_name}' is empty.")

        max_col = len(header_row)
        all_mapped_cols = [consignment_column, *target_cols]
        if any(col < 1 or col > max_col for col in all_mapped_cols):
            raise ValueError(
                f"Mapped column index is out of range (1..{max_col}) for worksheet '{sheet_name}'."
            )

        items: list[ConsignmentRowItem] = []
        seen: set[str] = set()
        blank_rows = 0
        duplicate_count = 0

        for row_number, row_vals in enumerate(rows_iter, start=2):
            raw_val = (
                row_vals[consignment_column - 1]
                if consignment_column - 1 < len(row_vals)
                else None
            )
            consignment = _cell_to_str(raw_val)
            if not consignment:
                blank_rows += 1
                continue

            if consignment in seen:
                duplicate_count += 1
            else:
                seen.add(consignment)

            items.append(
                ConsignmentRowItem(
                    row_number=row_number,
                    consignment_number=consignment,
                )
            )

        return items, blank_rows, duplicate_count
    finally:
        wb.close()
