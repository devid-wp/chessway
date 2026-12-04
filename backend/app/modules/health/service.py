from app.core.config import Settings
from app.modules.health.schemas import HealthResponse


def build_health_report(settings: Settings, database_ok: bool) -> HealthResponse:
    return HealthResponse(
        status="ok" if database_ok else "degraded",
        app=settings.app_name,
        version=settings.app_version,
        environment=settings.environment,
        database="ok" if database_ok else "unavailable",
    )
