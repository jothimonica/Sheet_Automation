from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from urllib.parse import parse_qs, urlparse

from backend.app.services.browser_service import (
    BrowserSession,
    submit_and_wait_for_result,
)


class _DemoTrackingHandler(BaseHTTPRequestHandler):
    """Local demo tracking site supporting same-tab redirect and popup result modes."""

    def log_message(self, format: str, *args) -> None:  # noqa: A002
        return

    def do_GET(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        params = parse_qs(parsed.query)

        if parsed.path == "/demo-redirect":
            self._send_html(
                """
                <!doctype html>
                <html><body>
                  <h1>Demo Courier (Redirect)</h1>
                  <form action="/result" method="get">
                    <input id="consignment-input" name="awb" type="text" />
                    <button id="track-btn" type="submit">Track</button>
                  </form>
                </body></html>
                """
            )
            return

        if parsed.path == "/demo-popup":
            self._send_html(
                """
                <!doctype html>
                <html><body>
                  <h1>Demo Courier (Popup)</h1>
                  <input id="consignment-input" type="text" />
                  <button id="track-btn" type="button" onclick="
                    const awb = document.getElementById('consignment-input').value;
                    window.open('/result?awb=' + encodeURIComponent(awb), '_blank');
                  ">Track</button>
                </body></html>
                """
            )
            return

        if parsed.path == "/result":
            awb = params.get("awb", [""])[0]
            self._send_html(
                f"""
                <!doctype html>
                <html><body>
                  <div id="result-card">
                    <span id="result-consignment">{awb}</span>
                    <span id="result-status">Delivered</span>
                    <span id="result-date">2026-12-28</span>
                  </div>
                </body></html>
                """
            )
            return

        self.send_response(404)
        self.end_headers()

    def _send_html(self, body: str) -> None:
        encoded = body.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(encoded)))
        self.end_headers()
        self.wfile.write(encoded)


def _start_demo_server() -> tuple[ThreadingHTTPServer, str]:
    server = ThreadingHTTPServer(("127.0.0.1", 0), _DemoTrackingHandler)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    host, port = server.server_address
    return server, f"http://{host}:{port}"


def test_playwright_proof_visible_redirect_and_popup() -> None:
    server, base_url = _start_demo_server()
    try:
        with BrowserSession(headless=False) as session:
            assert session.page is not None
            assert session._context is not None

            # 1. Same-tab redirect proof
            session.page.goto(f"{base_url}/demo-redirect")
            result_page = submit_and_wait_for_result(
                context=session._context,
                page=session.page,
                input_selector="#consignment-input",
                submit_selector="#track-btn",
                consignment_number="DEMO1001",
                result_selector="#result-card",
            )
            assert result_page.locator("#result-consignment").inner_text() == "DEMO1001"
            assert result_page.locator("#result-status").inner_text() == "Delivered"

            # 2. Popup / new-tab proof
            session.page.goto(f"{base_url}/demo-popup")
            popup_page = submit_and_wait_for_result(
                context=session._context,
                page=session.page,
                input_selector="#consignment-input",
                submit_selector="#track-btn",
                consignment_number="DEMO2002",
                result_selector="#result-card",
            )
            assert popup_page is not session.page
            assert popup_page.locator("#result-consignment").inner_text() == "DEMO2002"
            assert popup_page.locator("#result-status").inner_text() == "Delivered"
            popup_page.close()
    finally:
        server.shutdown()
        server.server_close()
