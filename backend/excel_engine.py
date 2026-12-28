"""In-memory Excel (.xlsx/.xlsm) and CSV inspection, task planning, and safe writer."""

from __future__ import annotations

import csv
import io
import os
import re
from dataclasses import dataclass
from typing import Any

from openpyxl import Workbook, load_workbook

from .security import MAX_ROWS, SecurityViolationError, sanitize_cell_value

STANDARD_EXTRACTION_FIELDS: dict[str, list[str]] = {
    "status": ["status", "current status", "tracking status", "delivery status", "state"],
    "expected_date": [
        "delivery date",
        "expected date",
        "expected delivery",
        "expected delivery date",
        "edd",
        "redd",
        "eta",
    ],
    "origin": ["origin", "from", "source", "pickup"],
    "destination": ["destination", "to", "city", "delivery city"],
    "weight": ["weight", "wt", "parcel weight"],
    "reference_number": ["reference number", "reference no", "ref", "ref no", "reference"],
    "shipment_number": ["shipment number", "shipment no", "consignment", "awb", "tracking id"],
}

LOOKUP_CANDIDATE_KEYWORDS = (
    "consignment",
    "tracking",
    "awb",
    "shipment",
    "docket",
    "waybill",
    "reference",
    "order",
    "id",
)


@dataclass
class WorkbookInspection:
    """Metadata and preview summary extracted from an in-memory spreadsheet."""

    sheet_names: list[str]
    selected_sheet: str
    headers: list[str]
    total_rows: int
    column_stats: list[dict[str, Any]]
    suggested_lookup: str
    suggested_mapping: dict[str, str]
    preview_rows: list[dict[str, Any]]


def _is_blank(val: Any) -> bool:
    return val is None or (isinstance(val, str) and val.strip() == "")


def _decode_csv_text(raw_bytes: bytes) -> str:
    try:
        return raw_bytes.decode("utf-8-sig")
    except UnicodeDecodeError:
        return raw_bytes.decode("latin-1")


def _read_csv_matrix(raw_bytes: bytes) -> list[list[str]]:
    text = _decode_csv_text(raw_bytes)
    reader = csv.reader(io.StringIO(text))
    rows: list[list[str]] = []
    for idx, row in enumerate(reader):
        if idx > MAX_ROWS:
            raise SecurityViolationError(f"Spreadsheet exceeds the {MAX_ROWS} row limit.")
        rows.append(row)
    return rows


def _suggest_field_for_header(header: str) -> str:
    normalized = re.sub(r"[^a-z0-9]+", " ", header.lower()).strip()
    for field_key, aliases in STANDARD_EXTRACTION_FIELDS.items():
        if normalized in aliases or any(alias in normalized for alias in aliases):
            return field_key
    return ""


def _suggest_lookup_column(headers: list[str], col_stats: list[dict[str, Any]]) -> str:
    non_empty_headers = {c["name"] for c in col_stats if c["non_empty"] > 0}
    for header in headers:
        if header not in non_empty_headers:
            continue
        low = header.lower()
        if any(k in low for k in LOOKUP_CANDIDATE_KEYWORDS):
            return header
    for stat in col_stats:
        if stat["non_empty"] > 0:
            return stat["name"]
    return headers[0] if headers else ""


def inspect_spreadsheet(
    raw_bytes: bytes, file_ext: str, requested_sheet: str = ""
) -> WorkbookInspection:
    """Parse workbook/CSV in RAM and return sheet structure, stats, and preview rows."""
    if file_ext == ".csv":
        matrix = _read_csv_matrix(raw_bytes)
        if not matrix:
            raise SecurityViolationError("The CSV file has no rows.")
        headers = [str(h).strip() for h in matrix[0]]
        data_rows = matrix[1:]
        sheet_names = ["CSV Data"]
        selected_sheet = "CSV Data"
    else:
        wb = load_workbook(io.BytesIO(raw_bytes), read_only=True, data_only=True)
        try:
            sheet_names = list(wb.sheetnames)
            if not sheet_names:
                raise SecurityViolationError("Workbook contains no worksheets.")
            selected_sheet = (
                requested_sheet if requested_sheet in sheet_names else wb.active.title
            )
            ws = wb[selected_sheet]
            rows_iter = ws.iter_rows(values_only=True)
            try:
                first_row = next(rows_iter)
            except StopIteration as exc:
                raise SecurityViolationError("Selected worksheet is empty.") from exc

            headers = [str(cell).strip() if cell is not None else "" for cell in first_row]
            data_rows = []
            for idx, row in enumerate(rows_iter, start=1):
                if idx > MAX_ROWS:
                    raise SecurityViolationError(
                        f"Worksheet exceeds the {MAX_ROWS} row safety limit."
                    )
                data_rows.append(list(row))
        finally:
            wb.close()

    # Trim trailing empty header columns
    while headers and headers[-1] == "":
        headers.pop()

    if not any(headers):
        raise SecurityViolationError("Column headings are missing in the first row.")

    # Deduplicate/normalize empty headers safely for display
    clean_headers: list[str] = []
    seen: dict[str, int] = {}
    for idx, h in enumerate(headers):
        name = h or f"Column {idx + 1}"
        if name in seen:
            seen[name] += 1
            name = f"{name} ({seen[name]})"
        else:
            seen[name] = 1
        clean_headers.append(name)

    num_cols = len(clean_headers)
    non_empty_counts = [0] * num_cols
    empty_counts = [0] * num_cols
    samples: list[list[str]] = [[] for _ in range(num_cols)]

    non_blank_rows = 0
    preview_rows: list[dict[str, Any]] = []

    for row_idx, raw_row in enumerate(data_rows, start=2):
        padded = list(raw_row[:num_cols]) + [None] * max(0, num_cols - len(raw_row))
        if all(_is_blank(v) for v in padded):
            continue
        non_blank_rows += 1
        row_dict: dict[str, Any] = {"_row_number": row_idx}
        for col_i, val in enumerate(padded):
            text_val = "" if val is None else str(val).strip()
            row_dict[clean_headers[col_i]] = text_val
            if _is_blank(val):
                empty_counts[col_i] += 1
            else:
                non_empty_counts[col_i] += 1
                if len(samples[col_i]) < 3:
                    samples[col_i].append(text_val)
        if len(preview_rows) < 8:
            preview_rows.append(row_dict)

    if non_blank_rows == 0:
        raise SecurityViolationError("No data rows found below the header row.")

    col_stats: list[dict[str, Any]] = []
    suggested_mapping: dict[str, str] = {}
    for idx, name in enumerate(clean_headers):
        suggested_field = _suggest_field_for_header(name)
        if suggested_field and empty_counts[idx] > 0:
            suggested_mapping[name] = suggested_field
        col_stats.append(
            {
                "name": name,
                "index": idx,
                "non_empty": non_empty_counts[idx],
                "empty": empty_counts[idx],
                "samples": samples[idx],
                "suggested_field": suggested_field,
            }
        )

    suggested_lookup = _suggest_lookup_column(clean_headers, col_stats)
    if suggested_lookup in suggested_mapping:
        suggested_mapping.pop(suggested_lookup, None)

    return WorkbookInspection(
        sheet_names=sheet_names,
        selected_sheet=selected_sheet,
        headers=clean_headers,
        total_rows=non_blank_rows,
        column_stats=col_stats,
        suggested_lookup=suggested_lookup,
        suggested_mapping=suggested_mapping,
        preview_rows=preview_rows,
    )


def plan_automation_rows(
    raw_bytes: bytes,
    file_ext: str,
    sheet_name: str,
    headers: list[str],
    lookup_column: str,
    selected_columns: list[str],
    fill_mode: str = "empty_only",
) -> list[dict[str, Any]]:
    """Extract the exact rows and target columns to process without modifying the source."""
    if lookup_column not in headers:
        raise SecurityViolationError("Selected lookup column does not exist.")
    for col in selected_columns:
        if col not in headers:
            raise SecurityViolationError(f"Selected target column '{col}' does not exist.")
        if col == lookup_column:
            raise SecurityViolationError("Target columns cannot include the lookup column.")

    lookup_idx = headers.index(lookup_column)
    target_indices = {col: headers.index(col) for col in selected_columns}

    if file_ext == ".csv":
        matrix = _read_csv_matrix(raw_bytes)
        raw_rows = [(idx + 2, row) for idx, row in enumerate(matrix[1:])]
    else:
        wb = load_workbook(io.BytesIO(raw_bytes), read_only=True, data_only=True)
        try:
            ws = wb[sheet_name] if sheet_name in wb.sheetnames else wb.active
            raw_rows = [
                (idx + 2, list(row))
                for idx, row in enumerate(ws.iter_rows(min_row=2, values_only=True))
            ]
        finally:
            wb.close()

    tasks: list[dict[str, Any]] = []
    for row_number, row_vals in raw_rows:
        padded = list(row_vals[: len(headers)]) + [None] * max(0, len(headers) - len(row_vals))
        lookup_raw = padded[lookup_idx]
        if _is_blank(lookup_raw):
            continue
        lookup_value = str(lookup_raw).strip()

        columns_to_fill: list[str] = []
        existing_values: dict[str, str] = {}
        for col, col_idx in target_indices.items():
            cell_val = padded[col_idx]
            existing_values[col] = "" if cell_val is None else str(cell_val).strip()
            if fill_mode == "overwrite" or _is_blank(cell_val):
                columns_to_fill.append(col)

        tasks.append(
            {
                "row_number": row_number,
                "lookup_value": lookup_value,
                "columns_to_fill": columns_to_fill,
                "existing_values": existing_values,
            }
        )

    if not tasks:
        raise SecurityViolationError(
            f"No non-empty records found in '{lookup_column}'."
        )
    return tasks


def write_updated_spreadsheet(
    raw_bytes: bytes,
    file_ext: str,
    sheet_name: str,
    headers: list[str],
    row_updates: dict[int, dict[str, str]],
    original_filename: str,
) -> tuple[bytes, str, str]:
    """Apply sanitized extracted values into a copy of the workbook/CSV in memory."""
    stem, ext = os.path.splitext(original_filename)
    safe_stem = stem or "Automated_Sheet"

    if file_ext == ".csv":
        matrix = _read_csv_matrix(raw_bytes)
        if not matrix:
            raise SecurityViolationError("Original CSV became unreadable.")
        header_len = len(headers)
        out_buffer = io.StringIO()
        writer = csv.writer(out_buffer)
        writer.writerow(matrix[0])
        for idx, row in enumerate(matrix[1:], start=2):
            padded = list(row) + [""] * max(0, header_len - len(row))
            updates = row_updates.get(idx)
            if updates:
                for col_name, new_val in updates.items():
                    if col_name in headers:
                        padded[headers.index(col_name)] = sanitize_cell_value(new_val)
            writer.writerow(padded)
        out_bytes = out_buffer.getvalue().encode("utf-8-sig")
        return out_bytes, f"{safe_stem}_Updated.csv", "text/csv; charset=utf-8"

    keep_vba = file_ext == ".xlsm"
    wb = load_workbook(io.BytesIO(raw_bytes), keep_vba=keep_vba)
    try:
        ws = wb[sheet_name] if sheet_name in wb.sheetnames else wb.active
        for row_number, updates in row_updates.items():
            for col_name, new_val in updates.items():
                if col_name not in headers:
                    continue
                col_idx = headers.index(col_name) + 1
                cell = ws.cell(row=row_number, column=col_idx)
                safe_text = sanitize_cell_value(new_val)
                cell.value = safe_text
                cell.data_type = "s"

        out_stream = io.BytesIO()
        wb.save(out_stream)
        out_bytes = out_stream.getvalue()
    finally:
        wb.close()

    out_ext = ".xlsm" if keep_vba else ".xlsx"
    mime = (
        "application/vnd.ms-excel.sheet.macroEnabled.12"
        if keep_vba
        else "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
    return out_bytes, f"{safe_stem}_Updated{out_ext}", mime


def build_sample_workbook_bytes() -> bytes:
    """Create a realistic sample .xlsx workbook in memory matching the Mock & DTDC flow."""
    wb = Workbook()
    ws = wb.active
    ws.title = "Shipments"
    headers = [
        "Customer Name",
        "Consignment Number",
        "Reference Number",
        "Origin",
        "Destination",
        "Weight",
        "Status",
        "Delivery Date",
    ]
    ws.append(headers)
    sample_records = [
        ["Aarav Logistics", "D1008513074", "REF-101", "", "", "", "", ""],
        ["Meera Exports", "7D137690827", "REF-102", "", "", "", "", ""],
        ["Kavin Traders", "7D134413271", "REF-103", "", "", "", "", ""],
        ["Nila Retail", "TEST12345", "REF-104", "", "", "", "", ""],
        ["Surya Textiles", "INVALID999", "REF-105", "", "", "", "", ""],
    ]
    for record in sample_records:
        ws.append(record)

    for col in ws.columns:
        max_len = max(len(str(cell.value or "")) for cell in col)
        ws.column_dimensions[col[0].column_letter].width = max(16, max_len + 4)

    buf = io.BytesIO()
    wb.save(buf)
    wb.close()
    return buf.getvalue()
