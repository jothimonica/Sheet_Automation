from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from urllib.parse import parse_qs, urlparse

from backend.app.schemas.extraction import TrackingSelectors
from backend.app.services.browser_service import BrowserSession
from backend.app.services.extraction import lookup_single_consignment


class _ExtractionDemoHandler(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args) -> None:  # noqa: A002
        return

    def do_GET(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        params = parse_qs(parsed.query)

        if parsed.path == "/search":
            self._send_html(
                """
                <!doctype html>
                <html><body>
                  <form action="/result" method="get">
                    <input id="consignment-input" name="awb" type="text" />
                    <button id="track-btn" type="submit">Track</button>
                  </form>
                </body></html>
                """
            )
            return

        if parsed.path == "/result":
            awb = params.get("awb", [""])[0]
            if awb == "MISSING1":
                body = '<div id="result-card"><div id="not-found">No record found.</div></div>'
            elif awb == "MISMATCH1":
                body = (
                    '<div id="result-card">'
                    '<span id="result-consignment">OTHER999</span>'
                    '<span id="result-status">Delivered</span>'
                    '<span id="result-date">2026-12-28</span>'
                    "</div>"
                )
            elif awb == "PARTIAL1":
                body = (
                    '<div id="result-card">'
                    '<span id="result-consignment">PARTIAL1</span>'
                    '<span id="result-status">In Transit</span>'
                    "</div>"
                )
            else:
                body = (
                    '<div id="result-card">'
                    f'<span id="result-consignment">{awb}</span>'
                    '<span id="result-status">Delivered</span>'
                    '<span id="result-date">2026-12-28</span>'
                    '<span id="result-location">Mumbai Hub</span>'
                    "</div>"
                )
            self._send_html(f"<!doctype html><html><body>{body}</body></html>")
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


def _start_server() -> tuple[ThreadingHTTPServer, str]:
    server = ThreadingHTTPServer(("127.0.0.1", 0), _ExtractionDemoHandler)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    host, port = server.server_address
    return server, f"http://{host}:{port}"


def test_single_consignment_extraction_and_validation() -> None:
    server, base_url = _start_server()
    selectors = TrackingSelectors()
    try:
        with BrowserSession(headless=True) as session:
            assert session.page is not None and session._context is not None

            # SUCCESS
            session.page.goto(f"{base_url}/search")
            ok = lookup_single_consignment(
                session._context, session.page, "OK12345", selectors
            )
            assert ok.state == "SUCCESS"
            assert ok.returned_consignment == "OK12345"
            assert ok.fields["status"] == "Delivered"
            assert ok.fields["delivery_date"] == "2026-12-28"
            assert ok.fields["location"] == "Mumbai Hub"

            # PARTIAL
            session.page.goto(f"{base_url}/search")
            partial = lookup_single_consignment(
                session._context, session.page, "PARTIAL1", selectors
            )
            assert partial.state == "PARTIAL"
            assert partial.fields["status"] == "In Transit"
            assert "delivery_date" not in partial.fields

            # MISMATCH
            session.page.goto(f"{base_url}/search")
            mismatch = lookup_single_consignment(
                session._context, session.page, "MISMATCH1", selectors
            )
            assert mismatch.state == "MISMATCH"
            assert mismatch.returned_consignment == "OTHER999"
            assert mismatch.fields == {}

            # NOT_FOUND
            session.page.goto(f"{base_url}/search")
            not_found = lookup_single_consignment(
                session._context, session.page, "MISSING1", selectors
            )
            assert not_found.state == "NOT_FOUND"
            assert not_found.fields == {}
    finally:
        server.shutdown()
        server.server_close()
