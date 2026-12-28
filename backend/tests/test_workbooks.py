from io import BytesIO
from pathlib import Path

import openpyxl
from fastapi.testclient import TestClient

from backend.app.core import config
from backend.app.main import app

client = TestClient(app)


def _make_xlsx_bytes() -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Shipments"
    ws.append(["Consignment", "Status", "Delivery Date"])
    ws.append(["D12345678", "", ""])
    ws.append(["D87654321", "Pending", ""])

    ws2 = wb.create_sheet("Summary")
    ws2.append(["Metric", "Count"])
    ws2.append(["Total", 2])

    buf = BytesIO()
    wb.save(buf)
    wb.close()
    return buf.getvalue()


def test_upload_valid_xlsx_preview_matches_source(tmp_path: Path, monkeypatch) -> None:
    uploads_dir = tmp_path / "uploads"
    monkeypatch.setattr("backend.app.api.workbooks.UPLOADS_DIR", uploads_dir)

    content = _make_xlsx_bytes()
    response = client.post(
        "/api/workbooks/upload",
        files={
            "file": (
                "shipments.xlsx",
                content,
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
    )

    assert response.status_code == 200
    data = response.json()
    assert data["filename"] == "shipments.xlsx"
    assert data["size_bytes"] == len(content)
    assert len(data["workbook_id"]) == 32

    saved_file = uploads_dir / f"{data['workbook_id']}.xlsx"
    assert saved_file.exists()

    assert len(data["sheets"]) == 2
    shipments = data["sheets"][0]
    assert shipments["name"] == "Shipments"
    assert shipments["total_rows"] == 3
    assert shipments["header_row"] == 1
    assert [c["header"] for c in shipments["columns"]] == [
        "Consignment",
        "Status",
        "Delivery Date",
    ]
    assert [c["letter"] for c in shipments["columns"]] == ["A", "B", "C"]
    assert shipments["rows"] == [
        {"row_number": 2, "values": ["D12345678", "", ""]},
        {"row_number": 3, "values": ["D87654321", "Pending", ""]},
    ]


def test_upload_rejects_non_xlsx_extension(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr("backend.app.api.workbooks.UPLOADS_DIR", tmp_path / "uploads")

    response = client.post(
        "/api/workbooks/upload",
        files={"file": ("shipments.csv", b"a,b\n1,2\n", "text/csv")},
    )
    assert response.status_code == 400
    assert "xlsx" in response.json()["detail"].lower()


def test_upload_rejects_invalid_xlsx_content(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr("backend.app.api.workbooks.UPLOADS_DIR", tmp_path / "uploads")

    response = client.post(
        "/api/workbooks/upload",
        files={"file": ("fake.xlsx", b"not a zip archive", "application/octet-stream")},
    )
    assert response.status_code == 400


def test_upload_rejects_oversized_file(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr("backend.app.api.workbooks.UPLOADS_DIR", tmp_path / "uploads")
    monkeypatch.setattr("backend.app.api.workbooks.MAX_UPLOAD_BYTES", 64)

    content = _make_xlsx_bytes()
    assert len(content) > 64

    response = client.post(
        "/api/workbooks/upload",
        files={"file": ("big.xlsx", content, "application/octet-stream")},
    )
    assert response.status_code == 413


def test_upload_sanitizes_path_traversal_filename(tmp_path: Path, monkeypatch) -> None:
    uploads_dir = tmp_path / "uploads"
    monkeypatch.setattr("backend.app.api.workbooks.UPLOADS_DIR", uploads_dir)

    content = _make_xlsx_bytes()
    response = client.post(
        "/api/workbooks/upload",
        files={"file": ("../../evil.xlsx", content, "application/octet-stream")},
    )
    assert response.status_code == 200
    data = response.json()
    assert data["filename"] == "evil.xlsx"
    assert not (tmp_path / "evil.xlsx").exists()
    assert (uploads_dir / f"{data['workbook_id']}.xlsx").exists()
