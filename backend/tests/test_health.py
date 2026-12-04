from fastapi.testclient import TestClient

from app.db.session import ping_database
from app.main import app


async def _db_up() -> bool:
    return True


async def _db_down() -> bool:
    return False


def test_health_ok(client: TestClient) -> None:
    app.dependency_overrides[ping_database] = _db_up

    response = client.get("/api/v1/health")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["database"] == "ok"
    assert body["app"] == "Chessway API"


def test_health_degraded_when_database_unavailable(client: TestClient) -> None:
    app.dependency_overrides[ping_database] = _db_down

    response = client.get("/api/v1/health")

    assert response.status_code == 503
    body = response.json()
    assert body["status"] == "degraded"
    assert body["database"] == "unavailable"
