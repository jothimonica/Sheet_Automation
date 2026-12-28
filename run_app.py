"""Launcher for the unprivileged Zero-Retention Sheet Automation web application."""

from __future__ import annotations

import uvicorn

from backend.security import ensure_non_privileged_execution

if __name__ == "__main__":
    ensure_non_privileged_execution()
    uvicorn.run(
        "backend.main:app",
        host="127.0.0.1",
        port=8000,
        reload=False,
        log_level="info",
    )
