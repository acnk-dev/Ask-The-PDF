import time
from collections.abc import Iterator

import psycopg
from psycopg_pool import ConnectionPool, PoolTimeout

from app.config import settings

pool = ConnectionPool(
    settings.database_url,
    min_size=1,
    max_size=10,
    timeout=5,
    open=False,
    check=ConnectionPool.check_connection,
)


def get_conn() -> Iterator[psycopg.Connection]:
    with pool.connection() as conn:
        yield conn


def check_database() -> dict:
    start = time.perf_counter()
    try:
        with pool.connection(timeout=2) as conn:
            row = conn.execute(
                "SELECT extversion FROM pg_extension WHERE extname = 'vector'"
            ).fetchone()
    except (psycopg.OperationalError, PoolTimeout) as exc:
        return {"status": "down", "error": type(exc).__name__}

    stats = pool.get_stats()
    return {
        "status": "up" if row else "down",
        "latency_ms": round((time.perf_counter() - start) * 1000, 1),
        "pgvector": row[0] if row else "missing",
        "pool": {"size": stats["pool_size"], "idle": stats["pool_available"]},
    }