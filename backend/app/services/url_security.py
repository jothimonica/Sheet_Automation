import ipaddress
import socket
from urllib.parse import urlparse

from backend.app.core.config import get_approved_courier_hosts


def _is_disallowed_ip(ip_str: str) -> bool:
    """Return True if an IP address is loopback, private, link-local, reserved, or multicast."""
    addr = ipaddress.ip_address(ip_str)
    return (
        addr.is_private
        or addr.is_loopback
        or addr.is_link_local
        or addr.is_reserved
        or addr.is_multicast
        or addr.is_unspecified
    )


def _host_matches_allowlist(hostname: str, allowed_hosts: list[str]) -> bool:
    normalized = hostname.lower().rstrip(".")
    return normalized in {h.lower().rstrip(".") for h in allowed_hosts}


def validate_tracking_url(
    url: str,
    allowed_hosts: list[str] | None = None,
    resolve_dns: bool = True,
) -> str:
    """Validate that a tracking URL is HTTPS, on the approved allowlist, and not local/private."""
    raw = url.strip()
    if not raw:
        raise ValueError("Tracking URL is required.")

    parsed = urlparse(raw)
    if parsed.scheme.lower() != "https":
        raise ValueError("Only HTTPS tracking URLs are allowed.")

    if parsed.username or parsed.password:
        raise ValueError("URLs containing embedded credentials are not allowed.")

    hostname = (parsed.hostname or "").strip().lower().rstrip(".")
    if not hostname:
        raise ValueError("Tracking URL must include a valid hostname.")

    if hostname in {"localhost", "localhost.localdomain"}:
        raise ValueError("Localhost destinations are not allowed.")

    # Reject raw IP literals immediately if private/local/reserved
    try:
        ipaddress.ip_address(hostname)
        raise ValueError("Direct IP address URLs are not allowed; use an approved domain.")
    except ValueError as exc:
        if "Direct IP address URLs" in str(exc):
            raise

    hosts = allowed_hosts if allowed_hosts is not None else get_approved_courier_hosts()
    if not _host_matches_allowlist(hostname, hosts):
        raise ValueError(
            f"Host '{hostname}' is not in the approved courier-host allowlist."
        )

    if resolve_dns:
        try:
            addr_infos = socket.getaddrinfo(hostname, parsed.port or 443, type=socket.SOCK_STREAM)
        except socket.gaierror as exc:
            raise ValueError(f"Could not resolve hostname '{hostname}'.") from exc

        for info in addr_infos:
            ip_str = info[4][0]
            if _is_disallowed_ip(ip_str):
                raise ValueError(
                    f"Host '{hostname}' resolved to a disallowed internal or reserved IP."
                )

    return raw
