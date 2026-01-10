"""Creates the app: startup and shutdown, error handlers, and the routes.

No endpoints live here; they are in app/api/routes.py.
"""

from contextlib import asynccontextmanager

import psycopg
from fastapi import FastAPI, Request
from psycopg_pool import PoolTimeout

from app import db
from app.embeddings import embeddings
from app.api.routes import router
from app.helpers.responses import api_response


@asynccontextmanager
async def lifespan(app: FastAPI):
    db.pool.open(wait=True)
    with db.pool.connection() as conn:
        db.create_tables(conn)  # does nothing if they already exist
    embeddings.load_model()  # once: every upload and question uses it
    yield
    db.pool.close()


app = FastAPI(title="AskThePDF", lifespan=lifespan)
app.include_router(router)


@app.exception_handler(psycopg.OperationalError)
@app.exception_handler(PoolTimeout)
def database_unavailable(request: Request, exc: Exception):
    return api_response(503, "Database is unavailable")