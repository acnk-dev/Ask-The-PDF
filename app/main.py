"""Creates the app: startup and shutdown, error handlers, and the routes.

No endpoints live here; they are in app/api/routes.py.
"""

from contextlib import asynccontextmanager

import psycopg
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from psycopg_pool import PoolTimeout
from starlette.exceptions import HTTPException

from app import db
from app.embeddings import embeddings
from app.api.routes import router
from app.helpers.responses import api_response

from fastapi.middleware.cors import CORSMiddleware
from app.config import settings
from app.rag import reranker

@asynccontextmanager
async def lifespan(app: FastAPI):
    db.pool.open(wait=True)
    with db.pool.connection() as conn:
        db.create_tables(conn)  # does nothing if they already exist
    embeddings.load_model()  # once: every upload and question uses it
    if settings.rerank:
        reranker.load_model()  # once too; skipped when RERANK=false
    yield
    db.pool.close()


app = FastAPI(title="AskThePDF", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(router)


@app.exception_handler(psycopg.OperationalError)
@app.exception_handler(PoolTimeout)
def database_unavailable(request: Request, exc: Exception):
    return api_response(503, "Database is unavailable")


# FastAPI's own errors (bad input, unknown URL, wrong method), in our JSON shape.
@app.exception_handler(RequestValidationError)
def invalid_request(request: Request, exc: RequestValidationError):
    errors = [
        {"field": ".".join(str(part) for part in error["loc"]), "problem": error["msg"]}
        for error in exc.errors()
    ]
    return api_response(422, "Invalid request", {"errors": errors})


@app.exception_handler(HTTPException)
def http_error(request: Request, exc: HTTPException):
    return api_response(exc.status_code, str(exc.detail))


# Anything not handled above (a bug, an error we didn't expect) still gets our
# JSON shape instead of FastAPI's plain-text "Internal Server Error".
# The full traceback is still printed in the server log.
@app.exception_handler(Exception)
def unexpected_error(request: Request, exc: Exception):
    return api_response(500, "Something went wrong on the server")