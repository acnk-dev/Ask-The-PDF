"""The app's HTTP endpoints."""

from fastapi import APIRouter

from app import db
from app.helpers.responses import api_response

router = APIRouter()


@router.get("/ping")
def ping():
    """Liveness: the app is running. Touches nothing else."""
    return api_response(200, "pong")


@router.get("/health")
def health():
    """Readiness: every service the app depends on is reachable."""
    checks = {"database": db.check_database()}
    healthy = all(check["status"] == "up" for check in checks.values())

    if healthy:
        return api_response(200, "All services are healthy", {"checks": checks})
    return api_response(503, "One or more services are down", {"checks": checks})