from pathlib import Path
from threading import Event

import openpyxl

from backend.app.schemas.extraction import TrackingResult
from backend.app.schemas.job import ColumnMapping, ConsignmentRowItem
from backend.app.services.controller import run_batch
from backend.app.services.job_store import JobRecord


def _build_job(tmp_path: Path) -> JobRecord:
    wb_path = tmp_path / "source.xlsx"
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Shipments"
    ws.append(["Consignment", "Status", "Delivery Date"])
    ws.append(["A1", "", ""])
    ws.append(["A2", "", ""])
    ws.append(["A3", "", ""])
    ws.append(["A4", "", ""])
    wb.save(wb_path)
    wb.close()

    return JobRecord(
        job_id="a" * 32,
        workbook_id="b" * 32,
        workbook_path=wb_path,
        mapping=ColumnMapping(
            sheet_name="Shipments",
            consignment_column=1,
            destination_columns={"status": 2, "delivery_date": 3},
        ),
        items=[
            ConsignmentRowItem(row_number=2, consignment_number="A1"),
            ConsignmentRowItem(row_number=3, consignment_number="A2"),
            ConsignmentRowItem(row_number=4, consignment_number="A3"),
            ConsignmentRowItem(row_number=5, consignment_number="A4"),
        ],
    )


def test_run_batch_processes_all_states_and_writes_copy(tmp_path: Path) -> None:
    job = _build_job(tmp_path)
    events: list[dict] = []

    def fake_lookup(awb: str) -> TrackingResult:
        if awb == "A1":
            return TrackingResult(
                requested_consignment=awb,
                returned_consignment=awb,
                state="SUCCESS",
                fields={"status": "Delivered", "delivery_date": "2026-12-28"},
            )
        if awb == "A2":
            return TrackingResult(
                requested_consignment=awb,
                returned_consignment=awb,
                state="PARTIAL",
                fields={"status": "In Transit"},
            )
        if awb == "A3":
            return TrackingResult(
                requested_consignment=awb,
                returned_consignment="WRONG",
                state="MISMATCH",
                fields={"status": "Nope"},
            )
        raise RuntimeError("network timeout")

    progress, out_path = run_batch(
        job=job,
        lookup_fn=fake_lookup,
        output_dir=tmp_path / "out",
        on_event=events.append,
    )

    assert job.state == "COMPLETED"
    assert progress.total == 4
    assert progress.processed == 4
    assert progress.success == 1
    assert progress.partial == 1
    assert progress.mismatch == 1
    assert progress.failed == 1
    assert progress.cancelled == 0
    assert out_path.exists()
    assert len(events) >= 6

    wb = openpyxl.load_workbook(out_path, data_only=True)
    try:
        ws = wb["Shipments"]
        assert ws.cell(row=2, column=2).value == "Delivered"
        assert ws.cell(row=3, column=2).value == "In Transit"
        assert ws.cell(row=4, column=2).value is None
        assert ws.cell(row=5, column=2).value is None
    finally:
        wb.close()


def test_run_batch_respects_cancellation(tmp_path: Path) -> None:
    job = _build_job(tmp_path)
    cancel = Event()

    def fake_lookup(awb: str) -> TrackingResult:
        cancel.set()
        return TrackingResult(
            requested_consignment=awb,
            returned_consignment=awb,
            state="SUCCESS",
            fields={"status": "Delivered", "delivery_date": "2026-12-28"},
        )

    progress, _ = run_batch(
        job=job,
        lookup_fn=fake_lookup,
        output_dir=tmp_path / "out",
        cancel_event=cancel,
    )

    assert job.state == "CANCELLED"
    assert progress.processed == 1
    assert progress.success == 1
    assert progress.cancelled == 3
