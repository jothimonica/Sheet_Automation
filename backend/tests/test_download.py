from io import BytesIO
from pathlib import Path

import openpyxl
from fastapi.testclient import TestClient

from backend.app.main import app

client = TestClient(app)


def _create_job(tmp_path: Path, monkeypatch) -> str:
    uploads_dir = tmp_path / "uploads"
    outputs_dir = tmp_path / "outputs"
    monkeypatch.setattr("backend.app.api.workbooks.UPLOADS_DIR", uploads_dir)
    monkeypatch.setattr("backend.app.services.job_store.UPLOADS_DIR", uploads_dir)
    monkeypatch.setattr("backend.app.api.jobs.OUTPUTS_DIR", outputs_dir)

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
    return job_res.json()["job_id"]


def test_download_and_cleanup_job_output(tmp_path: Path, monkeypatch) -> None:
    job_id = _create_job(tmp_path, monkeypatch)
    outputs_dir = tmp_path / "outputs"
    outputs_dir.mkdir(parents=True, exist_ok=True)
    out_file = outputs_dir / f"{job_id}_updated.xlsx"

    # Missing output returns 404
    missing_res = client.get(f"/api/jobs/{job_id}/download")
    assert missing_res.status_code == 404

    # Write dummy valid workbook
    wb = openpyxl.Workbook()
    wb.save(out_file)
    wb.close()

    ok_res = client.get(f"/api/jobs/{job_id}/download")
    assert ok_res.status_code == 200
    assert (
        ok_res.headers["content-type"]
        == "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
    assert len(ok_res.content) > 0

    # Cleanup removes temporary output
    cleanup_res = client.delete(f"/api/jobs/{job_id}/cleanup")
    assert cleanup_res.status_code == 200
    assert cleanup_res.json()["status"] == "cleaned"
    assert not out_file.exists()


def test_download_unknown_job_returns_404() -> None:
    res = client.get(f"/api/jobs/{'f' * 32}/download")
    assert res.status_code == 404
