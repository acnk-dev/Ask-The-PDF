# Commit 3: Add database pool and health endpoints

**Commit Hash:** `021b693`
**Date:** 2025-12-27 00:32 IST
**Commit Message:** feat: add database pool and health endpoints
**Phase:** 0 — Setup

## Overview

The first runnable version of the app: a PostgreSQL connection pool, one response format for every endpoint, and two health endpoints. This completes Phase 0.

## Problem / Motivation

Every later phase needs the database. Before building on it, we want to know that the app can reach it, that pgvector is installed, and that a database outage produces a clean 503 and not a stack trace.

## Request Flow

```
startup:   lifespan ──► pool.open(wait=True) ──► app accepts requests
                              │
                              └─ no database? startup fails

GET /ping    ──► ping()   ──► 200 "pong"             (no database)

GET /health  ──► health() ──► check_database()
                                 ├─ pgvector found ──► 200
                                 └─ down / missing ──► 503

shutdown:  lifespan ──► pool.close()
```

## Decisions

| Choice | Alternative | Why the alternative was rejected |
|---|---|---|
| Connection pool | New connection per request | Pays the connect cost on every request, and can exhaust PostgreSQL under load |
| `open=False`, opened in `lifespan` | Open at import time | Importing the module would connect to the database, even in tests |
| `wait=True` at startup | Connect lazily | The app would look fine and fail on the first real request |
| `check=ConnectionPool.check_connection` | No check | After a database restart the pool could hand out a dead connection |
| Plain `def` routes | `async def` | psycopg calls here block, which would freeze the event loop |
| Separate `/ping` and `/health` | One endpoint | "Is the process alive?" and "can it do its job?" need different answers. Restarting the app does not fix a dead database |
| Report only the exception class name | Return the error text | Error text can reveal hosts and user names |

## Changes Made

### `app/db.py` — the pool

```python
pool = ConnectionPool(
    settings.database_url,
    min_size=1,       # keep one connection ready
    max_size=10,      # never more than ten
    timeout=5,        # wait at most 5 s for a free one
    open=False,       # lifespan opens it
    check=ConnectionPool.check_connection,   # test before handing out
)


def get_conn() -> Iterator[psycopg.Connection]:
    with pool.connection() as conn:
        yield conn
```

`get_conn` is ready for `Depends(db.get_conn)`. No route uses it yet.

### `app/db.py` — the health check

`check_database()` asks PostgreSQL for the installed pgvector version, which tests two things with one query: the database answers, and the extension exists. It uses a shorter 2 second timeout so a health check never hangs for long.

### `app/responses.py`

```python
def api_response(code: int, message: str, data: Any = None) -> JSONResponse:
```

`status` is derived from `code`, so the two can't disagree. Keys whose value is `None` are dropped, which is why `/ping` has no `data` field.

### `app/main.py`

```python
@asynccontextmanager
async def lifespan(app: FastAPI):
    db.pool.open(wait=True)   # before the first request
    yield                     # app is running
    db.pool.close()           # after the last one


@app.exception_handler(psycopg.OperationalError)
@app.exception_handler(PoolTimeout)
def database_unavailable(request: Request, exc: Exception):
    return api_response(503, "Database is unavailable")
```

`lifespan` is `async def` because FastAPI requires an async context manager here. It runs only at startup and shutdown, so blocking in it is harmless.

## Concepts Introduced

**Decorators.** `@app.get("/ping")` registers the function below it as the handler for that path.

**Context managers (`with`).** `with pool.connection() as conn:` borrows a connection and always returns it, even if an exception is raised. If the block succeeds the transaction is committed, otherwise it is rolled back.

**Generators (`yield`).** A function with `yield` pauses there and resumes later. In `get_conn`, FastAPI runs up to `yield`, passes `conn` to the route, then resumes to clean up.

**Lifespan.** Code before `yield` runs at startup, code after it at shutdown.

**pgvector.** A PostgreSQL extension that adds a `vector` column type and distance operators. Embeddings will be stored in it in Phase 1.

## Framework Comparison

| Idea | FastAPI | Spring Boot | Laravel | Express |
|---|---|---|---|---|
| Route | `@app.get("/ping")` | `@GetMapping` | `Route::get` | `app.get` |
| Connection pool | `psycopg_pool` | HikariCP | per request by default | `pg.Pool` |
| Per-request resource | `Depends` + `yield` | injected bean, `@Transactional` | service container | middleware |
| Startup / shutdown | `lifespan` | `@PostConstruct` / `@PreDestroy` | service providers | code around `listen` |
| Global error handling | `exception_handler` | `@ControllerAdvice` | exception handler | error middleware |
| Health check | written by hand | Actuator `/health` | `/up` | written by hand |

## Testing Checklist

```bash
source .venv/bin/activate
uvicorn app.main:app --reload
```

```bash
curl -i http://127.0.0.1:8000/ping
curl -i http://127.0.0.1:8000/health
```

Results from the run before this commit:

```json
{"status":"success","code":200,"message":"pong"}
```

```json
{"status":"success","code":200,"message":"All services are healthy",
 "data":{"checks":{"database":{"status":"up","latency_ms":9.6,
 "pgvector":"0.6.0","pool":{"size":1,"idle":1}}}}}
```

To check by hand (not run for this commit):

- Stop PostgreSQL while the app is running: `/ping` should still return 200, `/health` should return 503.
- Start the app with PostgreSQL stopped: startup should fail.

No automated tests yet.

## Interview Questions

**1. What is the difference between liveness and readiness?**
Liveness says the process is running; if it fails, restart it. Readiness says it can serve requests; if it fails, stop sending traffic until it recovers.

**2. Why use plain `def` for routes that query the database?**
FastAPI runs `def` routes in a thread pool, so a blocking call occupies one thread. The same call inside `async def` blocks the event loop and stalls every request.

**3. Why pool connections?**
Opening a PostgreSQL connection is relatively expensive and each one is a server process. A pool reuses a few and puts an upper limit on them.

## Key Lesson

> A health check should test what the app actually needs: not just "can I connect?", but "is pgvector there?".
