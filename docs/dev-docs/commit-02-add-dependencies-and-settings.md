# Commit 2: Add dependencies and settings

**Commit Hash:** `2474396`
**Date:** 2025-12-27 00:23 IST
**Commit Message:** chore: add dependencies and settings
**Phase:** 0 — Setup

## Overview

Adds the list of Python packages the app needs, and one typed place to read configuration from.

## Problem / Motivation

The app needs a database URL, which differs per machine and contains a password. It must not be hard-coded, and a missing value should fail at startup, not on the first request.

## Decisions

| Choice | Alternative | Why the alternative was rejected |
|---|---|---|
| `pydantic-settings` | `os.environ[...]` where needed | Scattered, untyped, and a typo only shows up when that line runs |
| `pip freeze` with exact versions | Unpinned package names | A later install could pull a different, breaking version |
| psycopg 3, plain SQL | SQLAlchemy ORM | The vector and full-text queries are the thing to learn; an ORM hides them |
| `extra="ignore"` | Default (`forbid`) | An unrelated line in `.env` would stop the app from starting |

## Changes Made

### `app/config.py`

```python
class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str          # no default, so it is required


settings = Settings()          # built once, at import time
```

`database_url` is filled from `DATABASE_URL` (matching ignores case). A real environment variable wins over the `.env` file.

### `.env.example`

```
DATABASE_URL=postgresql://askpdf:your-password@localhost:5432/askpdf
```

Copy it to `.env` and put the real password in.

### `app/__init__.py`

Empty. It marks `app/` as a package, so `from app.config import settings` works.

### `requirements.txt`

Packages used directly:

| Package | Job |
|---|---|
| `fastapi` | Web framework |
| `uvicorn` | The server that runs the app |
| `psycopg`, `psycopg-binary` | PostgreSQL driver, with prebuilt C library |
| `psycopg-pool` | Connection pool |
| `pydantic-settings` | Typed settings from `.env` |

Installed because the above need them:

| Package | Job |
|---|---|
| `starlette` | The web toolkit FastAPI is built on |
| `pydantic`, `pydantic_core` | Data validation and its compiled core |
| `annotated-types`, `annotated-doc`, `typing-inspection`, `typing_extensions` | Type hint helpers |
| `anyio` | Async layer, including the thread pool for plain `def` routes |
| `h11`, `httptools` | HTTP parsing |
| `uvloop` | Faster event loop |
| `websockets` | WebSocket support |
| `watchfiles` | Powers `--reload` |
| `click` | Powers the `uvicorn` command line |
| `python-dotenv` | Reads `.env` files |
| `PyYAML` | YAML logging config for uvicorn |
| `idna` | International domain names |
| `opentelemetry-api` | Tracing interface pulled in as a dependency |

## Concepts Introduced

**Type hints.** `database_url: str` declares the expected type. Python itself does not enforce it, but Pydantic reads the hint and validates the value.

**Pydantic settings.** A class whose fields are filled from environment variables. If a required one is missing, creating the object raises a validation error naming the field.

## Framework Comparison

| Idea | Python | Spring Boot | Laravel | Node |
|---|---|---|---|---|
| Typed config | `BaseSettings` | `@ConfigurationProperties` | `config/*.php` | `zod` over `process.env` |
| Dependency list | `requirements.txt` | `pom.xml` | `composer.json` | `package.json` |
| Install | `pip install -r requirements.txt` | `mvn install` | `composer install` | `npm install` |

## Testing Checklist

```bash
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env      # only if you have no .env yet; then set the password
python -c "from app.config import settings; print('ok')"
```

Expected: `ok`. With no `DATABASE_URL` set anywhere, a `ValidationError` for `database_url`.

No automated tests yet.

## Interview Questions

**1. Why validate settings at startup?**
A bad deployment fails immediately with a clear message instead of failing later on a user's request.

**2. What does `pip freeze` give you that a hand-written list doesn't?**
Exact versions of every package, including indirect ones, so installs are repeatable.

**3. Why keep `.env.example` in git but not `.env`?**
The example documents which settings exist; the real file holds secrets.
