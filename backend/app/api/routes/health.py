from fastapi import APIRouter

from ...core.config import get_settings

settings = get_settings()
router = APIRouter()


@router.get("/health", tags=["health"])
def health_check() -> dict[str, str]:
    return {
        "status": "ok",
        "app": settings.APP_NAME,
        "environment": settings.APP_ENV,
    }
