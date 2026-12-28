from fastapi import APIRouter

from backend.app.core.config import APP_NAME, APP_VERSION
from backend.app.schemas.health import HealthResponse

router = APIRouter(tags=["health"])


@router.get("/api/health", response_model=HealthResponse)
def health_check() -> HealthResponse:
    """Return service health status and application metadata."""
    return HealthResponse(
        status="ok",
        app=APP_NAME,
        version=APP_VERSION,
    )
