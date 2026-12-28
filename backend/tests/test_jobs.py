from io import BytesIO
from pathlib import Path

import openpyxl
from fastapi.testclient import TestClient

from backend.app.main import app

client = TestClient(app)


def _upload_sample_workbook(uploads_dir: Path) -> str:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Shipments"
    ws.append(["Consignment", "Status", "Delivery Date", "Location"])
    ws.append(["D11111111", "", "", ""])
    ws.append(["", "", "", ""])  # blank row
    ws.append(["D22222222", "", "", ""])
    ws.append(["D11111111", "", "", ""])  # duplicate consignment

    buf = BytesIO()
    wb.save(buf)
    wb.close()

    res = client.post(
        "/api/workbooks/upload",
        files={
            "file": (
                "sample.xlsx",
                buf.getvalue(),
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
    )
    assert res.status_code == 200
    return res.json()["workbook_id"]


def test_create_and_get_job_persists_mapping(tmp_path: Path, monkeypatch) -> None:
    uploads_dir = tmp_path / "uploads"
    monkeypatch.setattr("backend.app.api.workbooks.UPLOADS_DIR", uploads_dir)
    monkeypatch.setattr("backend.app.services.job_store.UPLOADS_DIR", uploads_dir)

    workbook_id = _upload_sample_workbook(uploads_dir)

    create_res = client.post(
        "/api/jobs",
        json={
            "workbook_id": workbook_id,
            "mapping": {
                "sheet_name": "Shipments",
                "consignment_column": 1,
                "destination_columns": {
                    "status": 2,
                    "delivery_date": 3,
                },
            },
        },
    )
    assert create_res.status_code == 201
    created = create_res.json()
    assert created["workbook_id"] == workbook_id
    assert created["state"] == "CREATED"
    assert created["total_consignments"] == 3
    assert created["blank_rows"] == 1
    assert created["duplicate_count"] == 1
    assert created["mapping"]["sheet_name"] == "Shipments"
    assert created["mapping"]["consignment_column"] == 1
    assert created["mapping"]["destination_columns"] == {
        "status": 2,
        "delivery_date": 3,
    }

    get_res = client.get(f"/api/jobs/{created['job_id']}")
    assert get_res.status_code == 200
    assert get_res.json() == created


def test_create_job_rejects_missing_workbook(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr("backend.app.services.job_store.UPLOADS_DIR", tmp_path / "uploads")

    res = client.post(
        "/api/jobs",
        json={
            "workbook_id": "0" * 32,
            "mapping": {
                "sheet_name": "Shipments",
                "consignment_column": 1,
                "destination_columns": {"status": 2},
            },
        },
    )
    assert res.status_code == 404


def test_create_job_rejects_overlapping_columns(tmp_path: Path, monkeypatch) -> None:
    uploads_dir = tmp_path / "uploads"
    monkeypatch.setattr("backend.app.api.workbooks.UPLOADS_DIR", uploads_dir)
    monkeypatch.setattr("backend.app.services.job_store.UPLOADS_DIR", uploads_dir)

    workbook_id = _upload_sample_workbook(uploads_dir)

    res = client.post(
        "/api/jobs",
        json={
            "workbook_id": workbook_id,
            "mapping": {
                "sheet_name": "Shipments",
                "consignment_column": 1,
                "destination_columns": {"status": 1},
            },
        },
    )
    assert res.status_code == 400
    assert "cannot also be a destination column" in res.json()["detail"].lower()


def test_create_job_rejects_duplicate_destination_columns(tmp_path: Path, monkeypatch) -> None:
    uploads_dir = tmp_path / "uploads"
    monkeypatch.setattr("backend.app.api.workbooks.UPLOADS_DIR", uploads_dir)
    monkeypatch.setattr("backend.app.services.job_store.UPLOADS_DIR", uploads_dir)

    workbook_id = _upload_sample_workbook(uploads_dir)

    res = client.post(
        "/api/jobs",
        json={
            "workbook_id": workbook_id,
            "mapping": {
                "sheet_name": "Shipments",
                "consignment_column": 1,
                "destination_columns": {
                    "status": 2,
                    "delivery_date": 2,
                },
            },
        },
    )
    assert res.status_code == 400
    assert "distinct column" in res.json()["detail"].lower()


def test_create_job_rejects_invalid_sheet_or_column_bounds(tmp_path: Path, monkeypatch) -> None:
    uploads_dir = tmp_path / "uploads"
    monkeypatch.setattr("backend.app.api.workbooks.UPLOADS_DIR", uploads_dir)
    monkeypatch.setattr("backend.app.services.job_store.UPLOADS_DIR", uploads_dir)

    workbook_id = _upload_sample_workbook(uploads_dir)

    bad_sheet = client.post(
        "/api/jobs",
        json={
            "workbook_id": workbook_id,
            "mapping": {
                "sheet_name": "NonExistent",
                "consignment_column": 1,
                "destination_columns": {"status": 2},
            },
        },
    )
    assert bad_sheet.status_code == 400

    bad_col = client.post(
        "/api/jobs",
        json={
            "workbook_id": workbook_id,
            "mapping": {
                "sheet_name": "Shipments",
                "consignment_column": 1,
                "destination_columns": {"status": 99},
            },
        },
    )
    assert bad_col.status_code == 400
