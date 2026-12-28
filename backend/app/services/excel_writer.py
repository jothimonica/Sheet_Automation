import shutil
from pathlib import Path

import openpyxl

from backend.app.schemas.extraction import TrackingResult
from backend.app.schemas.job import ColumnMapping

WRITABLE_STATES = frozenset({"SUCCESS", "PARTIAL"})


def create_output_copy(source_path: Path, output_path: Path) -> Path:
    """Copy the original uploaded workbook to a separate output path without modifying the source."""
    if source_path.resolve() == output_path.resolve():
        raise ValueError("Output workbook path must differ from the original uploaded workbook.")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source_path, output_path)
    return output_path


def write_row_result(
    output_path: Path,
    mapping: ColumnMapping,
    row_number: int,
    result: TrackingResult,
) -> bool:
    """Write a validated tracking result into the matching row of the output workbook copy.

    Returns True if any cell was written, False if skipped (e.g. MISMATCH or NOT_FOUND).
    """
    if result.state not in WRITABLE_STATES:
        return False

    wb = openpyxl.load_workbook(output_path)
    try:
        if mapping.sheet_name not in wb.sheetnames:
            raise ValueError(f"Worksheet '{mapping.sheet_name}' not found in output workbook.")

        ws = wb[mapping.sheet_name]
        wrote_any = False
        for field_key, col_index in mapping.destination_columns.items():
            value = result.fields.get(field_key)
            if value:
                ws.cell(row=row_number, column=col_index, value=value)
                wrote_any = True

        if wrote_any:
            wb.save(output_path)
    finally:
        wb.close()

    if wrote_any:
        # Verify the saved workbook can still be reopened cleanly
        verify_wb = openpyxl.load_workbook(output_path, read_only=True)
        verify_wb.close()

    return wrote_any
