from contextlib import asynccontextmanager

import psycopg
from fastapi import FastAPI, Request
from psycopg_pool import PoolTimeout

from app import db
from app.responses import api_response


@asynccontextmanager
async def lifespan(app: FastAPI):
    db.pool.open(wait=True)
    yield
    db.pool.close()


app = FastAPI(title="AskThePDF", lifespan=lifespan)


@app.exception_handler(psycopg.OperationalError)
@app.exception_handler(PoolTimeout)
def database_unavailable(request: Request, exc: Exception):
    return api_response(503, "Database is unavailable")


@app.get("/ping")
def ping():
    return api_response(200, "pong")


@app.get("/health")
def health():
    checks = {"database": db.check_database()}
    healthy = all(check["status"] == "up" for check in checks.values())

    if healthy:
        return api_response(200, "All services are healthy", {"checks": checks})
    return api_response(503, "One or more services are down", {"checks": checks})