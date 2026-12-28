import pytest

from backend.app.services.url_security import validate_tracking_url


def test_validate_tracking_url_accepts_approved_https() -> None:
    url = validate_tracking_url(
        "https://www.dtdc.in/tracking.asp",
        allowed_hosts=["www.dtdc.in"],
        resolve_dns=False,
    )
    assert url == "https://www.dtdc.in/tracking.asp"


@pytest.mark.parametrize(
    "bad_url",
    [
        "http://www.dtdc.in/tracking",
        "https://localhost/login",
        "https://127.0.0.1/login",
        "https://192.168.1.10/login",
        "https://169.254.169.254/latest/meta-data",
        "https://evil.example.com/track",
        "https://user:pass@www.dtdc.in/login",
    ],
)
def test_validate_tracking_url_rejects_unsafe_or_unapproved(bad_url: str) -> None:
    with pytest.raises(ValueError):
        validate_tracking_url(
            bad_url,
            allowed_hosts=["www.dtdc.in"],
            resolve_dns=False,
        )
