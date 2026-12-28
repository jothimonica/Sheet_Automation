from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from backend.app.api.health import router as health_router
from backend.app.api.jobs import router as jobs_router
from backend.app.api.workbooks import router as workbooks_router
from backend.app.core.config import APP_NAME, APP_VERSION, CORS_ORIGINS


def create_app() -> FastAPI:
    """Create and configure the FastAPI application."""
    application = FastAPI(title=APP_NAME, version=APP_VERSION)

    application.add_middleware(
        CORSMiddleware,
        allow_origins=CORS_ORIGINS,
        allow_credentials=False,
        allow_methods=["GET", "POST"],
        allow_headers=["*"],
    )

    application.include_router(health_router)
    application.include_router(workbooks_router)
    application.include_router(jobs_router)
    return application


app = create_app()
