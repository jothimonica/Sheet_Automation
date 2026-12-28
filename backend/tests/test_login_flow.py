from io import BytesIO
from pathlib import Path
from types import SimpleNamespace

import openpyxl
from fastapi.testclient import TestClient

from backend.app.main import app

client = TestClient(app)


def _create_test_job(tmp_path: Path, monkeypatch) -> str:
    uploads_dir = tmp_path / "uploads"
    monkeypatch.setattr("backend.app.api.workbooks.UPLOADS_DIR", uploads_dir)
    monkeypatch.setattr("backend.app.services.job_store.UPLOADS_DIR", uploads_dir)

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Shipments"
    ws.append(["Consignment", "Status"])
    ws.append(["D12345678", ""])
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
    return job_res.json()["job_id"]


def test_login_start_and_confirm_flow(tmp_path: Path, monkeypatch) -> None:
    job_id = _create_test_job(tmp_path, monkeypatch)

    monkeypatch.setattr(
        "backend.app.api.jobs.validate_tracking_url",
        lambda url: "https://www.dtdc.in/tracking",
    )
    monkeypatch.setattr(
        "backend.app.api.jobs.open_job_browser_for_login",
        lambda job_id, tracking_url: "https://www.dtdc.in/login",
    )
    monkeypatch.setattr(
        "backend.app.api.jobs.get_job_browser_session",
        lambda jid: SimpleNamespace(page=SimpleNamespace(url="https://www.dtdc.in/dashboard")),
    )

    start_res = client.post(
        f"/api/jobs/{job_id}/login/start",
        json={"tracking_url": "https://www.dtdc.in/tracking"},
    )
    assert start_res.status_code == 200
    assert start_res.json()["state"] == "AWAITING_LOGIN"

    confirm_res = client.post(f"/api/jobs/{job_id}/login/confirm")
    assert confirm_res.status_code == 200
    assert confirm_res.json()["state"] == "AUTHENTICATED"
    assert confirm_res.json()["current_url"] == "https://www.dtdc.in/dashboard"


def test_login_start_rejects_unapproved_url(tmp_path: Path, monkeypatch) -> None:
    job_id = _create_test_job(tmp_path, monkeypatch)

    res = client.post(
        f"/api/jobs/{job_id}/login/start",
        json={"tracking_url": "http://localhost:8080/login"},
    )
    assert res.status_code == 400


def test_login_confirm_requires_active_session(tmp_path: Path, monkeypatch) -> None:
    job_id = _create_test_job(tmp_path, monkeypatch)
    monkeypatch.setattr("backend.app.api.jobs.get_job_browser_session", lambda jid: None)

    res = client.post(f"/api/jobs/{job_id}/login/confirm")
    assert res.status_code == 400
