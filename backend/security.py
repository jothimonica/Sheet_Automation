"""Security primitives, privilege checks, URL/SSRF validation, and zero-retention session store."""

from __future__ import annotations

import ctypes
import io
import ipaddress
import os
import re
import secrets
import socket
import threading
import time
import zipfile
from dataclasses import dataclass, field
from typing import Any, Optional
from urllib.parse import urlparse

MAX_UPLOAD_BYTES = 10 * 1024 * 1024  # 10 MB upload cap
MAX_UNZIPPED_BYTES = 50 * 1024 * 1024  # 50 MB zip-bomb cap
MAX_ROWS = 5000
SESSION_TTL_SECONDS = 20 * 60  # 20 minutes auto-purge

_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")
_PURE_NEGATIVE_NUMBER_RE = re.compile(r"^-\d+(?:\.\d+)?$")


class SecurityViolationError(ValueError):
    """Raised when an input or runtime state violates security policy."""


def is_running_as_admin() -> bool:
    """Return True if the current process holds administrative/root privileges."""
    if os.name == "nt":
        try:
            return bool(ctypes.windll.shell32.IsUserAnAdmin())
        except Exception:
            return False
    return hasattr(os, "geteuid") and os.geteuid() == 0


def ensure_non_privileged_execution() -> None:
    """Refuse to run website automation under elevated administrative privileges."""
    if is_running_as_admin():
        raise SecurityViolationError(
            "Refusing to run with administrative/root privileges. "
            "Start this application as a standard unprivileged user."
        )


def _is_disallowed_ip(ip_str: str) -> bool:
    """Return True for loopback, private, link-local, reserved, or multicast IPs."""
    ip_obj = ipaddress.ip_address(ip_str)
    return (
        ip_obj.is_private
        or ip_obj.is_loopback
        or ip_obj.is_link_local
        or ip_obj.is_multicast
        or ip_obj.is_reserved
        or ip_obj.is_unspecified
    )


def validate_target_url(raw_url: str) -> str:
    """Validate and normalize a user-provided target website URL against SSRF and unsafe schemes."""
    candidate = (raw_url or "").strip()
    if not candidate:
        raise SecurityViolationError("Please enter a website URL.")

    if not re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*://", candidate):
        candidate = f"https://{candidate}"

    parsed = urlparse(candidate)
    if parsed.scheme.lower() != "https":
        raise SecurityViolationError(
            "Only secure HTTPS websites (https://) are permitted for external automation."
        )

    if parsed.username or parsed.password:
        raise SecurityViolationError("URLs containing embedded credentials are not allowed.")

    hostname = (parsed.hostname or "").strip().lower()
    if not hostname or "." not in hostname or hostname in {"localhost", "localhost.localdomain"}:
        raise SecurityViolationError("Please enter a valid public domain name.")

    # Direct IP literal check
    try:
        ipaddress.ip_address(hostname)
        if _is_disallowed_ip(hostname):
            raise SecurityViolationError("Private, loopback, and metadata IP addresses are blocked.")
    except ValueError:
        pass

    # Resolve DNS to prevent DNS-rebind / internal network SSRF when online
    try:
        addr_info = socket.getaddrinfo(hostname, parsed.port or 443, type=socket.SOCK_STREAM)
        for family, _, _, _, sockaddr in addr_info:
            if family in (socket.AF_INET, socket.AF_INET6):
                resolved_ip = sockaddr[0].split("%")[0]
                if _is_disallowed_ip(resolved_ip):
                    raise SecurityViolationError(
                        "Target domain resolves to a restricted internal or loopback network."
                    )
    except socket.gaierror:
        # Allow if offline only after hostname syntax validation, or fail clearly during browser open
        if not re.fullmatch(r"[a-z0-9.-]+\.[a-z]{2,}", hostname):
            raise SecurityViolationError("Invalid target hostname.")

    return parsed.geturl()


def sanitize_filename(filename: str, fallback: str = "Spreadsheet.xlsx") -> str:
    """Strip path traversal and unsafe characters from user-supplied filenames."""
    base = os.path.basename((filename or "").replace("\\", "/")).strip()
    cleaned = re.sub(r"[^A-Za-z0-9._ -]", "_", base)
    return cleaned[:120] or fallback


def validate_spreadsheet_bytes(filename: str, raw_bytes: bytes) -> str:
    """Validate uploaded file extension, size limits, and container integrity."""
    if not raw_bytes:
        raise SecurityViolationError("The uploaded file is empty.")
    if len(raw_bytes) > MAX_UPLOAD_BYTES:
        raise SecurityViolationError("File exceeds the 10 MB security limit.")

    ext = os.path.splitext(filename)[1].lower()
    if ext not in {".xlsx", ".xlsm", ".csv"}:
        raise SecurityViolationError("Unsupported format. Please upload .xlsx, .xlsm, or .csv.")

    if ext in {".xlsx", ".xlsm"}:
        if not raw_bytes.startswith(b"PK\x03\x04"):
            raise SecurityViolationError("Invalid Excel container signature.")
        try:
            with zipfile.ZipFile(io.BytesIO(raw_bytes)) as zf:
                total_uncompressed = sum(info.file_size for info in zf.infolist())
                if total_uncompressed > MAX_UNZIPPED_BYTES:
                    raise SecurityViolationError(
                        "Spreadsheet uncompressed size exceeds safety limits."
                    )
                if "xl/workbook.xml" not in zf.namelist():
                    raise SecurityViolationError("Invalid Excel workbook structure.")
        except zipfile.BadZipFile as exc:
            raise SecurityViolationError("Corrupted or unreadable Excel workbook.") from exc
    else:
        try:
            raw_bytes.decode("utf-8-sig")
        except UnicodeDecodeError:
            try:
                raw_bytes.decode("latin-1")
            except UnicodeDecodeError as exc:
                raise SecurityViolationError("CSV file is not readable text.") from exc

    return ext


def sanitize_cell_value(value: Any) -> str:
    """Neutralize spreadsheet formula injection in untrusted website-extracted strings."""
    if value is None:
        return ""
    text = str(value).replace("\x00", "").strip()
    if not text:
        return ""
    if text[0] in _FORMULA_PREFIXES and not _PURE_NEGATIVE_NUMBER_RE.match(text):
        return "'" + text
    return text


@dataclass
class EphemeralSession:
    """Volatile in-memory state for a single user automation run. Never written to disk."""

    session_id: str
    created_at: float = field(default_factory=time.time)
    last_accessed: float = field(default_factory=time.time)
    portal_mode: str = "live"  # "live" | "mock"
    target_url: str = ""
    adapter_type: str = "auto"  # "auto" | "dtdc" | "mock_dtdc" | "universal"
    filename: str = ""
    file_ext: str = ""
    raw_bytes: Optional[bytes] = None
    sheet_names: list[str] = field(default_factory=list)
    selected_sheet: str = ""
    headers: list[str] = field(default_factory=list)
    lookup_column: str = ""
    selected_columns: list[str] = field(default_factory=list)
    field_mapping: dict[str, str] = field(default_factory=dict)
    fill_mode: str = "empty_only"  # "empty_only" | "overwrite"
    universal_config: dict[str, Any] = field(default_factory=dict)
    preview_rows: list[dict[str, Any]] = field(default_factory=list)
    job_status: str = "idle"  # idle | awaiting_user | running | paused_for_human | completed | failed | cancelled
    pause_reason: str = ""
    processed_count: int = 0
    total_count: int = 0
    updated_count: int = 0
    review_count: int = 0
    failed_count: int = 0
    current_record: str = ""
    results: list[dict[str, Any]] = field(default_factory=list)
    output_bytes: Optional[bytes] = None
    output_filename: str = ""
    output_content_type: str = ""
    error_message: str = ""
    browser_open: bool = False
    browser_controller: Any = None
    human_continue_event: Optional[threading.Event] = None
    cancel_requested: bool = False

    def touch(self) -> None:
        self.last_accessed = time.time()

    def clear_sensitive_data(self) -> None:
        """Overwrite/drop all user payloads and close any open browser context."""
        self.cancel_requested = True
        if self.human_continue_event is not None:
            self.human_continue_event.set()
        controller = self.browser_controller
        self.browser_controller = None
        self.browser_open = False
        if controller is not None:
            try:
                controller.close()
            except Exception:
                pass
        self.raw_bytes = None
        self.output_bytes = None
        self.preview_rows.clear()
        self.results.clear()
        self.headers.clear()
        self.selected_columns.clear()
        self.field_mapping.clear()
        self.universal_config.clear()
        self.target_url = ""
        self.filename = ""
        self.current_record = ""


class EphemeralSessionStore:
    """Thread-safe RAM-only session store with automatic TTL expiration."""

    def __init__(self, ttl_seconds: int = SESSION_TTL_SECONDS) -> None:
        self._ttl = ttl_seconds
        self._lock = threading.RLock()
        self._sessions: dict[str, EphemeralSession] = {}

    def create(self) -> EphemeralSession:
        self.purge_expired()
        session_id = secrets.token_urlsafe(32)
        session = EphemeralSession(session_id=session_id)
        with self._lock:
            self._sessions[session_id] = session
        return session

    def get(self, session_id: str) -> EphemeralSession:
        self.purge_expired()
        with self._lock:
            session = self._sessions.get(session_id)
            if session is None:
                raise KeyError("Session expired or not found. Start a new session.")
            session.touch()
            return session

    def wipe(self, session_id: str) -> bool:
        with self._lock:
            session = self._sessions.pop(session_id, None)
        if session is not None:
            session.clear_sensitive_data()
            return True
        return False

    def purge_expired(self) -> int:
        now = time.time()
        expired_ids: list[str] = []
        with self._lock:
            for sid, sess in self._sessions.items():
                if now - sess.last_accessed > self._ttl:
                    expired_ids.append(sid)
            expired_sessions = [self._sessions.pop(sid) for sid in expired_ids]
        for sess in expired_sessions:
            sess.clear_sensitive_data()
        return len(expired_sessions)

    def wipe_all(self) -> None:
        with self._lock:
            sessions = list(self._sessions.values())
            self._sessions.clear()
        for sess in sessions:
            sess.clear_sensitive_data()

    def active_count(self) -> int:
        with self._lock:
            return len(self._sessions)
