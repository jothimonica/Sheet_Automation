"""Isolated browser control, portal adapters, and orchestration for tracking jobs."""

from __future__ import annotations

import asyncio
import re
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Optional
from urllib.parse import urlparse

from playwright.async_api import (
    Browser,
    BrowserContext,
    Page,
    TimeoutError as PlaywrightTimeoutError,
    async_playwright,
)

from .excel_engine import plan_automation_rows, write_updated_spreadsheet
from .security import SecurityViolationError, sanitize_cell_value


CANONICAL_FIELDS = {
    "status",
    "expected_date",
    "origin",
    "destination",
    "weight",
    "reference_number",
    "shipment_number",
}


@dataclass
class ExtractionResult:
    values: dict[str, str] = field(default_factory=dict)
    status: str = "ok"
    message: str = ""
    is_invalid: bool = False


class AuthRequiredError(RuntimeError):
    """Raised when the portal needs manual sign-in or verification."""


def _clean(value: Any) -> str:
    if value is None:
        return ""
    return str(value).replace("\xa0", " ").strip()


def _normalise(value: Any) -> str:
    return re.sub(r"[\s\-]", "", _clean(value)).upper()


def _fresh_url(url: str) -> str:
    """Append a cache-busting query so re-navigations always refetch from the portal."""
    separator = "&" if "?" in url else "?"
    return f"{url}{separator}__sheet_automation={int(time.time() * 1000)}"


def _placeholder(value: str) -> str:
    return value.strip() if value and value.strip() else "N/A"


def detect_portal_adapter(url: str, portal_mode: str, adapter_type: str) -> str:
    """Choose the extraction adapter for a connected portal."""
    if portal_mode == "mock" or "/api/mock-portal" in url:
        return "mock_dtdc"
    if adapter_type == "mock_dtdc":
        return "mock_dtdc"
    if adapter_type == "dtdc":
        return "dtdc"
    if adapter_type == "universal":
        return "universal"
    hostname = (urlparse(url).hostname or "").lower()
    if "dtdc.com" in hostname:
        return "dtdc"
    return "universal"


class IsolatedBrowserController:
    """Own one disposable browser context and drive it from synchronous callers."""

    def __init__(self, allowed_mock_origin: str = "") -> None:
        self.allowed_mock_origin = (allowed_mock_origin or "").rstrip("/")
        self._loop = asyncio.new_event_loop()
        self._thread = threading.Thread(
            target=self._loop_runner, name="playwright-async-loop", daemon=True
        )
        self._thread.start()
        self._playwright = None
        self._browser: Optional[Browser] = None
        self._context: Optional[BrowserContext] = None
        self._page: Optional[Page] = None
        self._headless = True
        self._closed = False
        self._lock = threading.RLock()

    def _loop_runner(self) -> None:
        asyncio.set_event_loop(self._loop)
        self._loop.run_forever()

    def _submit(self, coroutine: Any, timeout: float) -> Any:
        future = asyncio.run_coroutine_threadsafe(coroutine, self._loop)
        return future.result(timeout=timeout)

    def _run_async(self, coroutine: Any, timeout: float = 180) -> Any:
        if self._closed:
            raise RuntimeError("Browser controller is closed.")
        return self._submit(coroutine, timeout)

    def _ensure_allowed(self, url: str) -> None:
        if not self.allowed_mock_origin:
            return
        parsed = urlparse(url)
        origin = f"{parsed.scheme}://{parsed.netloc}"
        if origin != self.allowed_mock_origin:
            raise SecurityViolationError(
                "Navigation blocked: URL is outside the approved test portal origin."
            )

    async def _ensure_browser_async(self, headless: bool) -> Page:
        if self._browser is None:
            self._playwright = await async_playwright().start()
            self._browser = await self._playwright.chromium.launch(headless=headless)
            self._headless = headless
        if self._context is None:
            self._context = await self._browser.new_context(
                viewport={"width": 1440, "height": 900},
                locale="en-IN",
                ignore_https_errors=False,
            )
        if self._page is None or self._page.is_closed():
            self._page = await self._context.new_page()
        return self._page

    async def _open_url_async(self, url: str, headless: bool) -> dict[str, str]:
        self._ensure_allowed(url)
        page = await self._ensure_browser_async(headless)
        await page.goto(url, wait_until="domcontentloaded", timeout=45000)
        try:
            await page.wait_for_load_state("networkidle", timeout=10000)
        except PlaywrightTimeoutError:
            pass
        await page.wait_for_timeout(500)
        return {"url": page.url, "title": await page.title()}

    def open_url(self, url: str, headless: bool = False) -> dict[str, str]:
        with self._lock:
            return self._run_async(self._open_url_async(url, headless), timeout=90)

    async def _inspect_async(self) -> dict[str, Any]:
        if self._page is None or self._page.is_closed():
            return {"open": False, "inputs": [], "buttons": []}
        page = self._page
        inputs = await page.locator("input, select, textarea").evaluate_all(
            """(elements) => elements.map((el, index) => {
                const tag = el.tagName.toLowerCase();
                const id = el.id ? '#' + el.id : '';
                const name = el.getAttribute('name') || '';
                const placeholder = el.getAttribute('placeholder') || '';
                const type = el.getAttribute('type') || tag;
                let selector = id;
                if (!selector && name) selector = tag + '[name="' + name + '"]';
                else if (!selector) selector = tag + ':nth-of-type(' + (index + 1) + ')';
                return {id: el.id || '', name: name, placeholder: placeholder, type: type, selector: selector};
            })"""
        )
        buttons = await page.locator(
            "button, [role='button'], input[type='submit'], input[type='button']"
        ).evaluate_all(
            """(elements) => elements.map((el, index) => {
                const tag = el.tagName.toLowerCase();
                const id = el.id ? '#' + el.id : '';
                const name = el.getAttribute('name') || '';
                const text = (el.innerText || el.value || '').trim().slice(0, 120);
                let selector = id;
                if (!selector && name) selector = tag + '[name="' + name + '"]';
                else if (!selector) selector = tag + ':nth-of-type(' + (index + 1) + ')';
                return {id: el.id || '', text: text, selector: selector};
            })"""
        )
        return {
            "open": True,
            "url": page.url,
            "title": await page.title(),
            "inputs": inputs,
            "buttons": buttons,
        }

    def inspect_current_page(self) -> dict[str, Any]:
        with self._lock:
            if self._closed:
                return {"open": False, "inputs": [], "buttons": []}
            try:
                return self._run_async(self._inspect_async(), timeout=30)
            except Exception:
                return {"open": False, "inputs": [], "buttons": []}

    def extract_tracking(
        self,
        target_url: str,
        lookup: str,
        adapter_type: str,
        field_mapping: dict[str, str],
        universal_config: dict[str, Any],
    ) -> ExtractionResult:
        with self._lock:
            if self._closed:
                raise RuntimeError("Browser controller is closed.")
            return self._run_async(
                self._extract_async(
                    target_url, lookup, adapter_type, field_mapping, universal_config
                ),
                timeout=120,
            )

    async def _extract_async(
        self,
        target_url: str,
        lookup: str,
        adapter_type: str,
        field_mapping: dict[str, str],
        universal_config: dict[str, Any],
    ) -> ExtractionResult:
        if adapter_type == "mock_dtdc":
            return await self._extract_mock_async(target_url, lookup)
        if adapter_type == "dtdc":
            return await self._extract_dtdc_async(
                target_url, lookup, field_mapping, universal_config
            )
        return await self._extract_universal_async(
            target_url, lookup, field_mapping, universal_config
        )

    async def _looks_like_login_async(self, page: Page) -> bool:
        if self._page is None or self._page.is_closed():
            return False
        if await page.locator('input[type="password"]').count() > 0:
            return True
        otp = page.locator(
            'input[placeholder*="otp" i], input[autocomplete*="one-time-code"]'
        )
        if await otp.count() > 0:
            return True
        parsed = urlparse(page.url)
        if parsed.path.lower() in {"/login", "/signin", "/sign-in", "/auth"}:
            return True
        return False

    async def _find_tracking_input_async(self, page: Page) -> Any:
        selectors = [
            'input[placeholder*="onsignment" i]',
            'input[placeholder*="awb" i]',
            'input[placeholder*="tracking" i]',
            'input[name*="onsignment" i]',
            'input[name*="awb" i]',
            'input[name*="tracking" i]',
            'input[id*="onsignment" i]',
            'input[id*="awb" i]',
            'input[id*="tracking" i]',
            'input[aria-label*="onsignment" i]',
            'input[aria-label*="tracking" i]',
        ]
        for selector in selectors:
            locator = page.locator(selector)
            if await locator.count() == 0:
                continue
            for index in range(await locator.count()):
                element = locator.nth(index)
                if not await element.is_visible():
                    continue
                input_type = (await element.get_attribute("type")) or ""
                if input_type.lower() == "password":
                    continue
                return element
        fallback = page.locator('input[type="text"], input:not([type])')
        for index in range(await fallback.count()):
            element = fallback.nth(index)
            if await element.is_visible():
                return element
        return None

    async def _extract_mock_async(self, target_url: str, lookup: str) -> ExtractionResult:
        page = await self._ensure_browser_async(self._headless)
        self._ensure_allowed(target_url)
        await page.goto(_fresh_url(target_url), wait_until="domcontentloaded", timeout=45000)
        await page.wait_for_timeout(300)

        input_locator = page.locator("#consignment")
        await input_locator.wait_for(state="visible", timeout=15000)
        await input_locator.fill(lookup)
        await page.locator("#searchButton").click()

        try:
            await page.wait_for_function(
                """() => {
                    const node = document.getElementById('result');
                    if (!node) return false;
                    const text = node.innerText || '';
                    return text.includes('Shipment Details')
                        || text.includes('Shipment Not Found')
                        || text.includes('Please enter a consignment number');
                }""",
                timeout=20000,
            )
        except PlaywrightTimeoutError:
            try:
                text = (await page.locator("#result").inner_text()).strip()
            except Exception:
                text = ""
            lowered = text.lower()
            if "not found" in lowered or "invalid" in lowered:
                return ExtractionResult(
                    status="not_found",
                    message="Shipment not found on the portal.",
                )
            if "please enter" in lowered:
                return ExtractionResult(
                    status="review",
                    message="The portal requires a consignment number.",
                )
            raise

        text = (await page.locator("#result").inner_text()).strip()
        lowered = text.lower()
        if "shipment not found" in lowered or "no records found" in lowered:
            return ExtractionResult(
                status="not_found",
                message="Shipment not found on the portal.",
            )
        if "please enter a consignment number" in lowered:
            return ExtractionResult(
                status="review",
                message="The portal requires a consignment number.",
            )

        values: dict[str, str] = {}
        id_map = {
            "origin": "origin",
            "destination": "destination",
            "weight": "weight",
            "trackingStatus": "status",
            "expectedDate": "expected_date",
        }
        for selector, key in id_map.items():
            locator = page.locator(f"#{selector}")
            if await locator.count():
                value = (await locator.first.inner_text()).strip()
                if value:
                    values[key] = value
        if "status" not in values:
            match = re.search(r"Current Status:\s*(.+)", text, re.I | re.S)
            if match:
                values["status"] = _clean(match.group(1))
        if not values:
            return ExtractionResult(
                status="review",
                message="The portal returned a page without readable tracking details.",
            )
        return ExtractionResult(values=values, status="ok")

    def _parse_dtdc_text(self, text: str, lookup: str) -> dict[str, Any]:
        wanted = _normalise(lookup)
        sections = re.split(r"Shipment no\s*", text, flags=re.I)[1:]
        for section in sections:
            match = re.match(
                r"\s*([A-Za-z0-9][A-Za-z0-9\-]*)\s*(\[Invalid\])?",
                section,
                re.I | re.S,
            )
            if not match:
                continue
            number = match.group(1)
            if _normalise(number) != wanted:
                continue

            is_invalid = bool(match.group(2))
            reference_match = re.search(
                r"Reference No\.\s*\n?\s*([^\n]+)", section, re.I
            )
            edd_match = re.search(r"EDD/REDD\s*\n?\s*([^\n]+)", section, re.I)
            status_match = re.search(
                r"Current Status\s*\n\s*(?!Shipment no\b)([^\n]*)",
                section,
                re.I | re.S,
            )
            reference = _clean(reference_match.group(1)) if reference_match else "N/A"
            expected = _clean(edd_match.group(1)) if edd_match else "N/A"
            status = _clean(status_match.group(1)) if status_match else ""
            if not status:
                status = "Not Displayed"
            if re.search(r"\binvalid\b", status, re.I):
                is_invalid = True
                status = "Invalid"
            if reference.lower() in {"n/a", "na", "-", ""}:
                reference = "N/A"
            if expected.lower() in {"n/a", "na", "-", ""}:
                expected = "N/A"
            return {
                "found": True,
                "shipment_number": number,
                "reference_number": reference,
                "expected_date": expected,
                "status": status,
                "is_invalid": is_invalid,
            }
        return {"found": False}

    async def _extract_dtdc_async(
        self,
        target_url: str,
        lookup: str,
        field_mapping: dict[str, str],
        universal_config: dict[str, Any],
    ) -> ExtractionResult:
        page = await self._ensure_browser_async(self._headless)
        self._ensure_allowed(target_url)
        await page.goto(_fresh_url(target_url), wait_until="domcontentloaded", timeout=45000)
        await page.wait_for_timeout(1500)

        if await self._looks_like_login_async(page):
            raise AuthRequiredError(
                "The portal is asking for sign-in or verification. "
                "Complete it in the browser window, then resume the job."
            )

        input_locator = await self._find_tracking_input_async(page)
        if input_locator is None:
            raise AuthRequiredError(
                "The tracking input was not found. Complete any verification "
                "in the browser window, then resume the job."
            )

        await input_locator.fill(lookup)
        submitted = False
        for label in ("Track", "Search", "Track Shipment"):
            button = page.get_by_role("button", name=re.compile(label, re.I)).first
            if await button.count() and await button.is_visible():
                await button.click()
                submitted = True
                break
        if not submitted:
            await input_locator.press("Enter")

        try:
            await page.wait_for_function(
                r"""() => {
                    const text = document.body ? document.body.innerText : '';
                    return /Shipment no|Reference No\.|Current Status|No records found|Shipment Not Found/i.test(text);
                }""",
                timeout=45000,
            )
        except PlaywrightTimeoutError:
            if await self._looks_like_login_async(page):
                raise AuthRequiredError(
                    "The portal asked for sign-in or verification while tracking. "
                    "Complete it in the browser window, then resume the job."
                )
            raise

        await page.wait_for_timeout(1000)
        if await self._looks_like_login_async(page):
            raise AuthRequiredError(
                "The portal redirected to a sign-in or verification page. "
                "Complete it in the browser window, then resume the job."
            )

        text = await page.locator("body").inner_text()
        parsed = self._parse_dtdc_text(text, lookup)
        if not parsed.get("found"):
            lowered = text.lower()
            if "not found" in lowered or "no records" in lowered:
                return ExtractionResult(
                    status="not_found",
                    message="Shipment not found on the portal.",
                )
            return ExtractionResult(
                status="review",
                message="The tracking page loaded but no matching shipment details were found.",
            )
        if parsed.get("is_invalid"):
            return ExtractionResult(
                values={"status": "Invalid"},
                status="review",
                message="The portal marked this consignment as invalid.",
                is_invalid=True,
            )

        values = {
            "shipment_number": parsed["shipment_number"],
            "reference_number": parsed["reference_number"],
            "expected_date": parsed["expected_date"],
            "status": parsed["status"],
        }
        return ExtractionResult(values=values, status="ok")

    def _parse_generic_values(
        self, text: str, field_mapping: dict[str, str]
    ) -> dict[str, str]:
        patterns = {
            "origin": r"(?:Origin|From|Pickup)\s*[:\-]\s*([^\n]+)",
            "destination": r"(?:Destination|To|Delivery City)\s*[:\-]\s*([^\n]+)",
            "weight": r"(?:Weight|Wt|Parcel Weight)\s*[:\-]\s*([^\n]+)",
            "status": r"(?:Current Status|Tracking Status|Delivery Status|Status)\s*[:\-]\s*([^\n]+)",
            "expected_date": r"(?:Expected Delivery|Expected Delivery Date|EDD/REDD|EDD|REDD|ETA|Delivery Date)\s*[:\-]\s*([^\n]+)",
            "reference_number": r"(?:Reference No\.?|Reference|Ref(?:erence)?(?:\s*No\.?)?)\s*[:\-]\s*([^\n]+)",
            "shipment_number": r"(?:Shipment (?:No|Number|AWB)|AWB|Tracking (?:ID|Number)|Consignment(?: Number)?)\s*[:\-]\s*([^\n]+)",
        }
        values: dict[str, str] = {}
        for _column, field_key in field_mapping.items():
            if field_key not in CANONICAL_FIELDS or field_key in values:
                continue
            pattern = patterns.get(field_key)
            if not pattern:
                continue
            match = re.search(pattern, text, re.I | re.M)
            if not match:
                continue
            value = _clean(match.group(1))
            if value and value.lower() not in {"n/a", "na", "-", "none"}:
                values[field_key] = value
        return values

    async def _extract_universal_async(
        self,
        target_url: str,
        lookup: str,
        field_mapping: dict[str, str],
        universal_config: dict[str, Any],
    ) -> ExtractionResult:
        page = await self._ensure_browser_async(self._headless)
        self._ensure_allowed(target_url)
        await page.goto(_fresh_url(target_url), wait_until="domcontentloaded", timeout=45000)
        await page.wait_for_timeout(500)

        if await self._looks_like_login_async(page):
            raise AuthRequiredError(
                "The portal is asking for sign-in or verification. "
                "Complete it in the browser window, then resume the job."
            )

        config = universal_config or {}
        search_selector = config.get("search_selector") or ""
        input_locator = None
        if search_selector:
            candidate = page.locator(search_selector)
            if await candidate.count() and await candidate.first.is_visible():
                input_locator = candidate.first
        if input_locator is None:
            input_locator = await self._find_tracking_input_async(page)
        if input_locator is None:
            raise AuthRequiredError(
                "No tracking input was found. Open the browser, complete any "
                "verification, then resume or configure a CSS selector."
            )

        await input_locator.fill(lookup)
        submit_selector = config.get("submit_selector") or ""
        if submit_selector:
            button = page.locator(submit_selector)
            if await button.count() and await button.first.is_visible():
                await button.first.click()
            else:
                await input_locator.press("Enter")
        else:
            await input_locator.press("Enter")

        wait_ms = int(config.get("result_wait_ms") or 1400)
        try:
            await page.wait_for_load_state("networkidle", timeout=15000)
        except PlaywrightTimeoutError:
            pass
        await page.wait_for_timeout(wait_ms)

        text = await page.locator("body").inner_text()
        lowered = text.lower()
        parsed = self._parse_generic_values(text, field_mapping)
        if "not found" in lowered or "no results" in lowered or "no records" in lowered:
            if not parsed:
                return ExtractionResult(
                    status="not_found",
                    message="No results found on the page.",
                )

        values: dict[str, str] = {}
        custom = config.get("custom_selectors") or {}
        for column, field_key in field_mapping.items():
            selector = custom.get(column)
            if not selector:
                continue
            if selector.startswith("css:"):
                locator = page.locator(selector[4:])
            else:
                locator = page.locator(f"text={selector}")
            if await locator.count():
                value = (await locator.first.inner_text()).strip()
                if value:
                    values[field_key] = value
        if not values:
            values = parsed
        if not values:
            return ExtractionResult(
                status="review",
                message="The page loaded but no tracking values could be read.",
            )
        return ExtractionResult(values=values, status="ok")

    async def _shutdown_async(self) -> None:
        if self._context is not None:
            try:
                await self._context.close()
            except Exception:
                pass
            self._context = None
        if self._browser is not None:
            try:
                await self._browser.close()
            except Exception:
                pass
            self._browser = None
        if self._playwright is not None:
            try:
                await self._playwright.stop()
            except Exception:
                pass
            self._playwright = None
        self._page = None

    def close(self) -> None:
        with self._lock:
            if self._closed:
                return
            self._closed = True
        try:
            self._submit(self._shutdown_async(), timeout=30)
        except Exception:
            pass
        try:
            self._loop.call_soon_threadsafe(self._loop.stop)
        except RuntimeError:
            pass
        self._thread.join(timeout=10)


def _status_column(field_mapping: dict[str, str], selected_columns: list[str]) -> Optional[str]:
    for column in selected_columns:
        if field_mapping.get(column) == "status":
            return column
    return None


def _build_updates(
    extraction: ExtractionResult,
    task: dict[str, Any],
    field_mapping: dict[str, str],
    selected_columns: list[str],
) -> dict[str, str]:
    updates: dict[str, str] = {}
    for column in task.get("columns_to_fill", []):
        if column not in selected_columns:
            continue
        field_key = field_mapping.get(column, column)
        value = extraction.values.get(field_key)
        if value is not None and str(value).strip():
            updates[column] = sanitize_cell_value(str(value))
    return updates


def _wait_for_human_continue(session: Any) -> bool:
    event = session.human_continue_event
    while not session.cancel_requested:
        if event is not None and event.is_set():
            event.clear()
            return True
        time.sleep(0.25)
    return False


def _pause_for_human(session: Any, reason: str) -> None:
    session.job_status = "paused_for_human"
    session.pause_reason = reason
    session.human_continue_event = threading.Event()
    session.human_continue_event.clear()


def _start_controller(
    session: Any, mock_origin: str
) -> tuple[IsolatedBrowserController, bool]:
    existing = session.browser_controller
    if isinstance(existing, IsolatedBrowserController):
        return existing, False

    headless = session.adapter_type == "mock_dtdc"
    controller = IsolatedBrowserController(allowed_mock_origin=mock_origin)
    session.browser_controller = controller
    try:
        controller.open_url(session.target_url, headless=headless)
        return controller, headless
    except Exception:
        controller.close()
        session.browser_controller = None
        if headless:
            raise
        fallback = IsolatedBrowserController(allowed_mock_origin=mock_origin)
        session.browser_controller = fallback
        try:
            fallback.open_url(session.target_url, headless=True)
            return fallback, True
        except Exception:
            fallback.close()
            session.browser_controller = None
            raise


def run_automation_job(session: Any, mock_origin: str) -> None:
    """Run every queued lookup in a background thread and update the session."""
    controller: Optional[IsolatedBrowserController] = None
    row_updates: dict[int, dict[str, str]] = {}
    try:
        tasks = plan_automation_rows(
            raw_bytes=session.raw_bytes,
            file_ext=session.file_ext,
            sheet_name=session.selected_sheet,
            headers=session.headers,
            lookup_column=session.lookup_column,
            selected_columns=session.selected_columns,
            fill_mode=session.fill_mode,
        )
    except Exception as exc:
        session.job_status = "failed"
        session.error_message = f"Could not prepare the automation plan: {exc}"
        return

    session.total_count = len(tasks)
    session.processed_count = 0
    session.updated_count = 0
    session.review_count = 0
    session.failed_count = 0
    session.results = []
    session.error_message = ""
    session.pause_reason = ""
    session.job_status = "running"

    try:
        controller, _ = _start_controller(session, mock_origin)

        for index, task in enumerate(tasks, start=1):
            if session.cancel_requested:
                session.job_status = "cancelled"
                break

            session.processed_count = index
            session.current_record = task["lookup_value"]

            extraction: Optional[ExtractionResult] = None
            while True:
                try:
                    extraction = controller.extract_tracking(
                        target_url=session.target_url,
                        lookup=task["lookup_value"],
                        adapter_type=session.adapter_type,
                        field_mapping=session.field_mapping,
                        universal_config=session.universal_config,
                    )
                    break
                except AuthRequiredError as exc:
                    if session.cancel_requested:
                        session.job_status = "cancelled"
                        break
                    _pause_for_human(session, str(exc))
                    if not _wait_for_human_continue(session):
                        session.job_status = "cancelled"
                        break
                    session.job_status = "running"
                    session.pause_reason = ""
                except Exception as exc:
                    session.failed_count += 1
                    session.results.append(
                        {
                            "row_number": task["row_number"],
                            "record": task["lookup_value"],
                            "status": "failed",
                            "values": {},
                            "message": f"Automation error: {exc}",
                        }
                    )
                    extraction = None
                    break

            if session.job_status == "cancelled":
                break
            if extraction is None:
                continue

            if not task.get("columns_to_fill"):
                session.results.append(
                    {
                        "row_number": task["row_number"],
                        "record": task["lookup_value"],
                        "status": "skipped",
                        "values": {},
                        "message": "All selected target columns already contain values; skipped.",
                    }
                )
                continue

            updates = _build_updates(
                extraction,
                task,
                session.field_mapping,
                session.selected_columns,
            )
            if extraction.status == "not_found":
                status_column = _status_column(
                    session.field_mapping, session.selected_columns
                )
                if status_column and status_column not in updates:
                    updates[status_column] = "Not Found"
                row_updates[task["row_number"]] = updates
                entry = {
                    "row_number": task["row_number"],
                    "record": task["lookup_value"],
                    "status": "needs_review",
                    "values": updates,
                    "message": extraction.message or "Shipment not found.",
                }
                session.review_count += 1
            elif extraction.is_invalid:
                status_column = _status_column(
                    session.field_mapping, session.selected_columns
                )
                if status_column:
                    updates[status_column] = "Invalid"
                row_updates[task["row_number"]] = updates
                entry = {
                    "row_number": task["row_number"],
                    "record": task["lookup_value"],
                    "status": "needs_review",
                    "values": updates,
                    "message": extraction.message or "The portal marked this consignment as invalid.",
                }
                session.review_count += 1
            elif updates:
                row_updates[task["row_number"]] = updates
                entry = {
                    "row_number": task["row_number"],
                    "record": task["lookup_value"],
                    "status": "updated",
                    "values": updates,
                    "message": "Tracking details extracted and queued for the workbook.",
                }
                session.updated_count += 1
            else:
                entry = {
                    "row_number": task["row_number"],
                    "record": task["lookup_value"],
                    "status": "needs_review",
                    "values": {},
                    "message": extraction.message or "No tracking details could be read.",
                }
                session.review_count += 1

            session.results.append(entry)

        if session.job_status != "cancelled":
            try:
                output_bytes, output_filename, output_type = write_updated_spreadsheet(
                    raw_bytes=session.raw_bytes,
                    file_ext=session.file_ext,
                    sheet_name=session.selected_sheet,
                    headers=session.headers,
                    row_updates=row_updates,
                    original_filename=session.filename,
                )
            except Exception as exc:
                session.job_status = "failed"
                session.error_message = f"Could not save the updated workbook: {exc}"
            else:
                session.output_bytes = output_bytes
                session.output_filename = output_filename
                session.output_content_type = output_type
                session.job_status = "completed"
                session.error_message = ""
    except AuthRequiredError as exc:
        session.job_status = "paused_for_human"
        session.pause_reason = str(exc)
    except Exception as exc:
        session.job_status = "failed"
        session.error_message = str(exc)
    finally:
        if controller is not None and session.job_status in {
            "completed",
            "failed",
            "cancelled",
        }:
            try:
                controller.close()
            except Exception:
                pass
            if session.browser_controller is controller:
                session.browser_controller = None
                session.browser_open = False
