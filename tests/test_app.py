"""End-to-end verification suite for security, Excel engine, FastAPI server, and Playwright automation."""

from __future__ import annotations

import asyncio
import io
import json
import socket
import sys
import threading
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path

import uvicorn
from openpyxl import load_workbook

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.automation_engine import IsolatedBrowserController
from backend.excel_engine import (
    build_sample_workbook_bytes,
    inspect_spreadsheet,
    plan_automation_rows,
    write_updated_spreadsheet,
)
from backend.main import app, store
from backend.security import (
    EphemeralSessionStore,
    SecurityViolationError,
    ensure_non_privileged_execution,
    sanitize_cell_value,
    validate_spreadsheet_bytes,
    validate_target_url,
)


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


_NO_PROXY_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def _http_json(
    base_url: str,
    path: str,
    method: str = "GET",
    body: dict | None = None,
    token: str | None = None,
) -> tuple[int, dict[str, str], dict]:
    headers = {}
    data = None
    if token:
        headers["X-Session-Token"] = token
    if body is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(body).encode("utf-8")

    req = urllib.request.Request(f"{base_url}{path}", data=data, headers=headers, method=method)
    try:
        with _NO_PROXY_OPENER.open(req, timeout=15) as resp:
            resp_headers = {k.lower(): v for k, v in resp.headers.items()}
            return resp.status, resp_headers, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as err:
        resp_headers = {k.lower(): v for k, v in err.headers.items()}
        payload = json.loads(err.read().decode("utf-8"))
        return err.code, resp_headers, payload


class SecurityAndEngineTests(unittest.TestCase):
    def test_non_privileged_runtime(self):
        ensure_non_privileged_execution()

    def test_async_playwright_inside_running_asyncio_loop(self):
        async def _inside_loop():
            ctrl = IsolatedBrowserController()
            try:
                info = ctrl.open_url("about:blank", headless=True)
                self.assertEqual(info["url"], "about:blank")
                inspected = ctrl.inspect_current_page()
                self.assertTrue(inspected["open"])
            finally:
                ctrl.close()

        asyncio.run(_inside_loop())

    def test_ssrf_and_url_validation(self):
        self.assertEqual(
            validate_target_url("https://www.dtdc.com/track-your-shipment/"),
            "https://www.dtdc.com/track-your-shipment/",
        )
        blocked_urls = [
            "http://example.com",
            "file:///C:/Windows/System32",
            "javascript:alert(1)",
            "https://localhost/admin",
            "https://127.0.0.1/secret",
            "https://169.254.169.254/latest/meta-data/",
            "https://192.168.1.1/",
            "https://user:pass@example.com/",
        ]
        for bad in blocked_urls:
            with self.subTest(url=bad):
                with self.assertRaises(SecurityViolationError):
                    validate_target_url(bad)

    def test_formula_injection_sanitization(self):
        self.assertEqual(sanitize_cell_value("=CMD|'/C calc'!A0"), "'=CMD|'/C calc'!A0")
        self.assertEqual(sanitize_cell_value("+SUM(A1:A2)"), "'+SUM(A1:A2)")
        self.assertEqual(sanitize_cell_value('@HYPERLINK("http://evil")'), '\'@HYPERLINK("http://evil")')
        self.assertEqual(sanitize_cell_value("-1+1"), "'-1+1")
        self.assertEqual(sanitize_cell_value("-42.5"), "-42.5")
        self.assertEqual(sanitize_cell_value("Delivered"), "Delivered")

    def test_spreadsheet_validation_and_roundtrip(self):
        sample_bytes = build_sample_workbook_bytes()
        ext = validate_spreadsheet_bytes("Sample_Deliveries.xlsx", sample_bytes)
        self.assertEqual(ext, ".xlsx")

        inspection = inspect_spreadsheet(sample_bytes, ext)
        self.assertEqual(inspection.total_rows, 5)
        self.assertEqual(inspection.suggested_lookup, "Consignment Number")
        self.assertEqual(inspection.suggested_mapping.get("Status"), "status")

        tasks = plan_automation_rows(
            sample_bytes,
            ext,
            inspection.selected_sheet,
            inspection.headers,
            "Consignment Number",
            ["Status", "Origin"],
        )
        self.assertEqual(len(tasks), 5)

        out_bytes, out_name, _ = write_updated_spreadsheet(
            sample_bytes,
            ext,
            inspection.selected_sheet,
            inspection.headers,
            {2: {"Status": "=EVIL()", "Origin": "Chennai"}},
            "Sample_Deliveries.xlsx",
        )
        self.assertEqual(out_name, "Sample_Deliveries_Updated.xlsx")
        wb = load_workbook(io.BytesIO(out_bytes), data_only=False)
        ws = wb.active
        self.assertEqual(ws.cell(row=2, column=7).value, "'=EVIL()")
        self.assertEqual(ws.cell(row=2, column=4).value, "Chennai")
        wb.close()

        with self.assertRaises(SecurityViolationError):
            validate_spreadsheet_bytes("bad.xlsx", b"not-a-zip")
        with self.assertRaises(SecurityViolationError):
            validate_spreadsheet_bytes("macro.exe", b"MZ...")

    def test_ephemeral_store_wipe(self):
        s_store = EphemeralSessionStore(ttl_seconds=60)
        sess = s_store.create()
        sess.raw_bytes = b"secret"
        sess.output_bytes = b"output"
        sess.target_url = "https://example.com"
        self.assertTrue(s_store.wipe(sess.session_id))
        self.assertIsNone(sess.raw_bytes)
        self.assertIsNone(sess.output_bytes)
        self.assertEqual(sess.target_url, "")
        with self.assertRaises(KeyError):
            s_store.get(sess.session_id)

    def test_live_server_end_to_end_playwright_mock_portal(self):
        port = _free_port()
        config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning")
        server = uvicorn.Server(config)
        server.install_signal_handlers = lambda: None
        thread = threading.Thread(target=server.run, daemon=True)
        thread.start()

        base_url = f"http://127.0.0.1:{port}"
        try:
            for _ in range(40):
                try:
                    code, hdrs, data = _http_json(base_url, "/api/health")
                    if code == 200:
                        break
                except Exception:
                    time.sleep(0.1)
            else:
                self.fail("Uvicorn test server did not start in time.")

            self.assertEqual(hdrs.get("cache-control"), "no-store, no-cache, must-revalidate, max-age=0")
            self.assertEqual(hdrs.get("x-frame-options"), "DENY")
            self.assertEqual(hdrs.get("x-content-type-options"), "nosniff")
            self.assertTrue(data["zero_retention"])
            self.assertFalse(data["privileged"])

            with _NO_PROXY_OPENER.open(f"{base_url}/", timeout=10) as spa_resp:
                self.assertEqual(spa_resp.status, 200)
                spa_html = spa_resp.read().decode("utf-8")
                self.assertIn("Sheet Automation", spa_html)

            code, _, created = _http_json(base_url, "/api/session", method="POST")
            self.assertEqual(code, 200)
            token = created["session_id"]

            # SSRF attempt rejected
            code, _, _ = _http_json(
                base_url,
                "/api/session/connect",
                method="POST",
                token=token,
                body={"portal_mode": "live", "target_url": "http://127.0.0.1:8000"},
            )
            self.assertEqual(code, 400)

            # Connect built-in mock portal
            code, _, conn = _http_json(
                base_url,
                "/api/session/connect",
                method="POST",
                token=token,
                body={"portal_mode": "mock", "target_url": ""},
            )
            self.assertEqual(code, 200)
            self.assertEqual(conn["adapter_type"], "mock_dtdc")

            # Load sample workbook
            code, _, sample = _http_json(base_url, "/api/session/sample", method="POST", token=token)
            self.assertEqual(code, 200)
            self.assertEqual(sample["total_rows"], 5)

            # Configure columns
            code, _, cfg = _http_json(
                base_url,
                "/api/session/configure",
                method="POST",
                token=token,
                body={
                    "lookup_column": "Consignment Number",
                    "selected_columns": ["Origin", "Destination", "Weight", "Status", "Delivery Date"],
                    "field_mapping": {
                        "Origin": "origin",
                        "Destination": "destination",
                        "Weight": "weight",
                        "Status": "status",
                        "Delivery Date": "expected_date",
                    },
                    "fill_mode": "empty_only",
                    "universal_config": {},
                },
            )
            self.assertEqual(code, 200)
            self.assertEqual(cfg["cells_to_fill"], 25)

            # Run real Playwright automation against /api/mock-portal
            code, _, started = _http_json(base_url, "/api/session/run", method="POST", token=token)
            self.assertEqual(code, 200)
            self.assertTrue(started["started"])

            status_data = {}
            for _ in range(80):
                _, _, status_data = _http_json(base_url, "/api/session/status", token=token)
                if status_data["job_status"] in {"completed", "failed", "cancelled"}:
                    break
                time.sleep(0.25)

            self.assertEqual(status_data.get("job_status"), "completed", status_data)
            self.assertEqual(status_data.get("updated_count"), 4)
            self.assertEqual(status_data.get("review_count"), 1)
            self.assertEqual(status_data.get("failed_count"), 0)

            # Download updated workbook and auto-wipe immediately
            dl_req = urllib.request.Request(
                f"{base_url}/api/session/download",
                data=json.dumps({"wipe_after": True}).encode("utf-8"),
                headers={"Content-Type": "application/json", "X-Session-Token": token},
                method="POST",
            )
            with _NO_PROXY_OPENER.open(dl_req, timeout=15) as dl_resp:
                self.assertEqual(dl_resp.status, 200)
                xlsx_bytes = dl_resp.read()

            wb = load_workbook(io.BytesIO(xlsx_bytes), data_only=True)
            ws = wb.active
            self.assertEqual(ws.cell(row=2, column=4).value, "Chennai")
            self.assertEqual(ws.cell(row=2, column=5).value, "London")
            self.assertEqual(ws.cell(row=2, column=7).value, "Delivered")
            self.assertEqual(ws.cell(row=6, column=7).value, "Not Found")
            wb.close()

            # Verify session was completely wiped from RAM after download
            code, _, _ = _http_json(base_url, "/api/session/status", token=token)
            self.assertEqual(code, 404)
            self.assertEqual(store.active_count(), 0)
        finally:
            server.should_exit = True
            thread.join(timeout=5)


if __name__ == "__main__":
    unittest.main()
