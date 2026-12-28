from contextlib import suppress

from playwright.sync_api import BrowserContext, Page

from backend.app.schemas.extraction import TrackingResult, TrackingSelectors
from backend.app.services.browser_service import submit_and_wait_for_result


def _normalize_id(value: str | None) -> str:
    if not value:
        return ""
    return "".join(value.strip().upper().split())


def _safe_text(page: Page, selector: str | None, timeout_ms: int = 1_500) -> str:
    if not selector:
        return ""
    with suppress(Exception):
        loc = page.locator(selector).first
        if loc.count() > 0:
            text = loc.inner_text(timeout=timeout_ms).strip()
            return text
    return ""


def extract_and_validate_result(
    page: Page,
    requested_consignment: str,
    selectors: TrackingSelectors,
    required_fields: list[str] | None = None,
) -> TrackingResult:
    """Read displayed shipment fields and validate the returned consignment number."""
    if selectors.not_found_selector:
        not_found_text = _safe_text(page, selectors.not_found_selector)
        if not_found_text:
            return TrackingResult(
                requested_consignment=requested_consignment,
                returned_consignment=None,
                state="NOT_FOUND",
                fields={},
                message=not_found_text,
            )

    returned_raw = _safe_text(page, selectors.consignment_selector)
    if not returned_raw:
        return TrackingResult(
            requested_consignment=requested_consignment,
            returned_consignment=None,
            state="NOT_FOUND",
            fields={},
            message="No consignment number found on the results page.",
        )

    if _normalize_id(returned_raw) != _normalize_id(requested_consignment):
        return TrackingResult(
            requested_consignment=requested_consignment,
            returned_consignment=returned_raw,
            state="MISMATCH",
            fields={},
            message=f"Returned consignment '{returned_raw}' does not match '{requested_consignment}'.",
        )

    field_map = {
        "status": selectors.status_selector,
        "delivery_date": selectors.delivery_date_selector,
        "location": selectors.location_selector,
        "remarks": selectors.remarks_selector,
    }
    extracted: dict[str, str] = {}
    for key, sel in field_map.items():
        if sel:
            val = _safe_text(page, sel)
            if val:
                extracted[key] = val

    expected = required_fields if required_fields is not None else ["status", "delivery_date"]
    missing = [key for key in expected if not extracted.get(key)]
    if missing:
        return TrackingResult(
            requested_consignment=requested_consignment,
            returned_consignment=returned_raw,
            state="PARTIAL",
            fields=extracted,
            message=f"Missing fields: {', '.join(missing)}.",
        )

    return TrackingResult(
        requested_consignment=requested_consignment,
        returned_consignment=returned_raw,
        state="SUCCESS",
        fields=extracted,
        message="Consignment matched and all required fields extracted.",
    )


def lookup_single_consignment(
    context: BrowserContext,
    page: Page,
    consignment_number: str,
    selectors: TrackingSelectors,
    required_fields: list[str] | None = None,
    timeout_ms: int = 10_000,
) -> TrackingResult:
    """Search one consignment, wait for results (same-tab or popup), and validate."""
    target_page = submit_and_wait_for_result(
        context=context,
        page=page,
        input_selector=selectors.input_selector,
        submit_selector=selectors.submit_selector,
        consignment_number=consignment_number,
        result_selector=selectors.result_selector,
        timeout_ms=timeout_ms,
    )
    try:
        return extract_and_validate_result(
            page=target_page,
            requested_consignment=consignment_number,
            selectors=selectors,
            required_fields=required_fields,
        )
    finally:
        if target_page is not page:
            with suppress(Exception):
                target_page.close()
