from fastapi import APIRouter

from server.api.schemas.health import Health

router = APIRouter()


@router.get("/health")
def read_health() -> Health:
    """Say that the service is running."""
    return Health(status="ok")
