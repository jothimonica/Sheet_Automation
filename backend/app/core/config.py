import os
from pathlib import Path

APP_NAME = "Sheet Automation"
APP_VERSION = "0.1.0"

BASE_DIR = Path(__file__).resolve().parents[3]
STORAGE_DIR = BASE_DIR / "storage"
UPLOADS_DIR = STORAGE_DIR / "uploads"
OUTPUTS_DIR = STORAGE_DIR / "outputs"

MAX_UPLOAD_BYTES = 10 * 1024 * 1024  # 10 MB
PREVIEW_ROW_LIMIT = 50

CORS_ORIGINS = [
    "http://127.0.0.1:5173",
    "http://localhost:5173",
]

# TODO: Confirm exact authorized courier host(s) with the user (Section 15).
DEFAULT_APPROVED_COURIER_HOSTS = [
    "www.dtdc.in",
    "tracking.dtdc.com",
    "www.bluedart.com",
    "www.delhivery.com",
    "track.delhivery.com",
]


def get_approved_courier_hosts() -> list[str]:
    """Return configured approved HTTPS courier hostnames."""
    env_val = os.getenv("SHEET_AUTOMATION_ALLOWED_HOSTS", "").strip()
    if env_val:
        return [h.strip().lower() for h in env_val.split(",") if h.strip()]
    return [h.lower() for h in DEFAULT_APPROVED_COURIER_HOSTS]
