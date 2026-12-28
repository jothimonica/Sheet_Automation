from pathlib import Path

import openpyxl

from backend.app.schemas.extraction import TrackingResult
from backend.app.schemas.job import ColumnMapping
from backend.app.services.excel_writer import create_output_copy, write_row_result


def _make_workbook(path: Path) -> None:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Shipments"
    ws.append(["Consignment", "Status", "Delivery Date"])
    ws.append(["D100", "", ""])
    ws.append(["D200", "", ""])
    wb.save(path)
    wb.close()


def test_write_row_result_updates_copy_and_preserves_original(tmp_path: Path) -> None:
    src = tmp_path / "original.xlsx"
    out = tmp_path / "output.xlsx"
    _make_workbook(src)
    original_bytes = src.read_bytes()

    create_output_copy(src, out)
    mapping = ColumnMapping(
        sheet_name="Shipments",
        consignment_column=1,
        destination_columns={"status": 2, "delivery_date": 3},
    )

    ok_result = TrackingResult(
        requested_consignment="D100",
        returned_consignment="D100",
        state="SUCCESS",
        fields={"status": "Delivered", "delivery_date": "2026-12-28"},
    )
    assert write_row_result(out, mapping, row_number=2, result=ok_result) is True

    mismatch_result = TrackingResult(
        requested_consignment="D200",
        returned_consignment="D999",
        state="MISMATCH",
        fields={"status": "ShouldNotWrite"},
    )
    assert write_row_result(out, mapping, row_number=3, result=mismatch_result) is False

    # Original file must remain byte-for-byte intact
    assert src.read_bytes() == original_bytes

    wb = openpyxl.load_workbook(out, data_only=True)
    try:
        ws = wb["Shipments"]
        assert ws.cell(row=2, column=2).value == "Delivered"
        assert ws.cell(row=2, column=3).value == "2026-12-28"
        assert ws.cell(row=3, column=2).value is None
    finally:
        wb.close()
