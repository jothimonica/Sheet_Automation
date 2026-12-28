
# Sheet Automation

Locally runnable web application for automated courier shipment tracking from Excel workbooks.

## Overview

Sheet Automation lets a user:
1. Upload an `.xlsx` workbook and preview its worksheets and rows.
2. Map the consignment-number column and destination tracking columns.
3. Provide an approved HTTPS courier tracking URL.
4. Log in manually (including OTP/MFA) in a visible Playwright Chromium browser.
5. Run sequential consignment lookups with live WebSocket progress updates.
6. Validate returned consignment numbers and write results into a separate output copy of the workbook.
7. Download the updated `.xlsx` workbook securely.

## Tech Stack

- **Frontend:** React, TypeScript, Vite
- **Backend:** Python, FastAPI, Pydantic, OpenPyXL, Playwright for Python, WebSockets
- **Tooling:** `pytest`, `ruff`, `pip-audit`

## Project Structure

```text
excel automtion_ii/
├── backend/
│   ├── app/
│   │   ├── api/         # Upload, jobs, status, download endpoints
│   │   ├── core/        # Configuration and logging
│   │   ├── schemas/     # Pydantic request/response models
│   │   └── services/    # Excel reader/writer, browser, extraction, controller, URL security
│   └── tests/           # Backend unit and integration tests
├── frontend/
│   └── src/
│       ├── components/  # Reusable UI components
│       ├── pages/       # Dashboard views
│       ├── services/    # API and WebSocket clients
│       └── types/       # TypeScript interfaces
├── storage/             # Runtime-only temporary uploads and outputs (git-ignored)
├── docs/                # Project documentation
├── .gitignore
└── README.md
```

## Status

Phase 0 (Inspect and Plan) complete. Subsequent phases will be implemented incrementally.
