from contextlib import suppress
from dataclasses import dataclass, field
from typing import Optional

from playwright.sync_api import Browser, BrowserContext, Page, Playwright, sync_playwright


@dataclass
class BrowserSession:
    """Manages an isolated Playwright Chromium browser context for a single job."""

    headless: bool = False
    _playwright: Optional[Playwright] = field(default=None, init=False, repr=False)
    _browser: Optional[Browser] = field(default=None, init=False, repr=False)
    _context: Optional[BrowserContext] = field(default=None, init=False, repr=False)
    page: Optional[Page] = field(default=None, init=False, repr=False)

    def start(self) -> Page:
        """Launch Chromium and open a fresh isolated browser context and page."""
        self._playwright = sync_playwright().start()
        self._browser = self._playwright.chromium.launch(headless=self.headless)
        self._context = self._browser.new_context()
        self.page = self._context.new_page()
        return self.page

    def close(self) -> None:
        """Safely close page, context, browser, and Playwright runtime."""
        if self._context is not None:
            with suppress(Exception):
                self._context.close()
            self._context = None
        if self._browser is not None:
            with suppress(Exception):
                self._browser.close()
            self._browser = None
        if self._playwright is not None:
            with suppress(Exception):
                self._playwright.stop()
            self._playwright = None
        self.page = None

    def __enter__(self) -> "BrowserSession":
        self.start()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        self.close()


def submit_and_wait_for_result(
    context: BrowserContext,
    page: Page,
    input_selector: str,
    submit_selector: str,
    consignment_number: str,
    result_selector: str,
    timeout_ms: int = 10_000,
) -> Page:
    """Fill a tracking input, click submit, and wait for results in same tab or popup.

    Returns the Page (original or newly opened popup/tab) where `result_selector` appears.
    """
    locator = page.locator(input_selector)
    locator.wait_for(state="visible", timeout=timeout_ms)
    locator.fill(consignment_number)

    new_pages: list[Page] = []

    def _on_page(popup: Page) -> None:
        new_pages.append(popup)

    context.on("page", _on_page)
    try:
        page.locator(submit_selector).click(timeout=timeout_ms)

        # Give a brief window for a popup/new-tab to open if the site uses target=_blank/window.open
        if not new_pages:
            with suppress(Exception):
                page.wait_for_timeout(300)

        target_page = new_pages[-1] if new_pages else page
        target_page.wait_for_load_state("domcontentloaded", timeout=timeout_ms)
        target_page.locator(result_selector).wait_for(
            state="visible", timeout=timeout_ms
        )
        return target_page
    finally:
        context.remove_listener("page", _on_page)


_ACTIVE_SESSIONS: dict[str, BrowserSession] = {}


def open_job_browser_for_login(job_id: str, tracking_url: str) -> str:
    """Launch a visible isolated Chromium window for manual user login."""
    existing = _ACTIVE_SESSIONS.pop(job_id, None)
    if existing is not None:
        existing.close()

    session = BrowserSession(headless=False)
    page = session.start()
    try:
        page.goto(tracking_url, wait_until="domcontentloaded", timeout=30_000)
        _ACTIVE_SESSIONS[job_id] = session
        return page.url
    except Exception:
        session.close()
        raise


def get_job_browser_session(job_id: str) -> BrowserSession | None:
    """Return the active BrowserSession for a job, if any."""
    return _ACTIVE_SESSIONS.get(job_id)


def close_job_browser_session(job_id: str) -> None:
    """Close and remove the active BrowserSession for a job."""
    session = _ACTIVE_SESSIONS.pop(job_id, None)
    if session is not None:
        session.close()
