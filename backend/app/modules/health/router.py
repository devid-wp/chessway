from typing import Annotated

from fastapi import APIRouter, Depends, Response, status

from app.core.config import Settings, get_settings
from app.db.session import ping_database
from app.modules.health.schemas import HealthResponse
from app.modules.health.service import build_health_report

router = APIRouter(prefix="/health", tags=["health"])


@router.get(
    "",
    response_model=HealthResponse,
    responses={status.HTTP_503_SERVICE_UNAVAILABLE: {"model": HealthResponse}},
)
async def health(
    response: Response,
    settings: Annotated[Settings, Depends(get_settings)],
    database_ok: Annotated[bool, Depends(ping_database)],
) -> HealthResponse:
    """Report application status. Returns 503 when the database is unreachable."""
    report = build_health_report(settings, database_ok)
    if report.status != "ok":
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return report
