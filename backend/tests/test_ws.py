from io import BytesIO
from pathlib import Path

import openpyxl
from fastapi.testclient import TestClient

from backend.app.main import app

client = TestClient(app)


def test_websocket_sends_initial_job_snapshot(tmp_path: Path, monkeypatch) -> None:
    uploads_dir = tmp_path / "uploads"
    monkeypatch.setattr("backend.app.api.workbooks.UPLOADS_DIR", uploads_dir)
    monkeypatch.setattr("backend.app.services.job_store.UPLOADS_DIR", uploads_dir)

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Shipments"
    ws.append(["Consignment", "Status"])
    ws.append(["D123", ""])
    buf = BytesIO()
    wb.save(buf)
    wb.close()

    up = client.post(
        "/api/workbooks/upload",
        files={
            "file": (
                "shipments.xlsx",
                buf.getvalue(),
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
    )
    assert up.status_code == 200
    workbook_id = up.json()["workbook_id"]

    job_res = client.post(
        "/api/jobs",
        json={
            "workbook_id": workbook_id,
            "mapping": {
                "sheet_name": "Shipments",
                "consignment_column": 1,
                "destination_columns": {"status": 2},
            },
        },
    )
    assert job_res.status_code == 201
    job_id = job_res.json()["job_id"]

    with client.websocket_connect(f"/api/jobs/ws/{job_id}") as ws_conn:
        snapshot = ws_conn.receive_json()
        assert snapshot["job_id"] == job_id
        assert snapshot["type"] == "snapshot"
        assert snapshot["state"] == "CREATED"
        assert snapshot["total_consignments"] == 1
