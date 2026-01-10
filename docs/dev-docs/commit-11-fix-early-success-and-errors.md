# Commit 11: Commit before responding and return clear errors

**Date:** 2026-01-10 12:30 IST
**Commit Message:** fix: commit before responding and return clear errors
**Phase:** 2 — Basic RAG, and 5 — Finish

## Overview

Fixes the problems listed as Known Limitations in commit 10: an upload could report success before it was saved, Groq failures and bad input did not come back in the app's JSON shape, a failed ingest left its file behind, and `/health` checked only the database.

## Problem / Motivation

| Symptom | Expected | Actual | Cause |
|---|---|---|---|
| 201 before the data is saved | Success only after the commit | The commit ran after the response | `get_conn` committed on exit, which FastAPI runs after sending |
| Groq rate limit | A clear error | Plain `Internal Server Error` | Not caught |
| Empty LLM reply | A clear error | Crash on `.strip()` of `None` | Not checked |
| Failed ingest | Nothing left behind | The PDF stayed in the upload folder | Cleanup covered only two errors |
| Bad input or unknown URL | `api_response` shape | FastAPI's own shape | No handlers |
| Groq or model unavailable | `/health` says so | 200 | Not checked |

## Decisions

| Decision | Chosen | Rejected, and why |
|---|---|---|
| When to commit | Autocommit on the pool, with `conn.transaction()` for the insert | `Depends(..., scope="function")`: the connection would still sit in a transaction through parsing and embedding |
| Rate limit status | 429 | 500: the client could not tell it should retry |
| Other Groq failures | 502 | 503: kept for the database being down |
| Cleanup | Remove the file on any ingest error | Listing error types: the next new one would leak again |
| Same file uploaded twice at once | Return the stored document | 500 from the unique constraint |
| Groq health check | List models | A test question: costs tokens. `models.retrieve`: returned not found for `openai/gpt-oss-120b` |

## Changes Made

### `app/db.py`

```python
kwargs={"autocommit": True},
```

Single statements save at once. `insert_document` already used `conn.transaction()`, which is now a real transaction that commits when its block ends.

### `app/api/routes.py` and `app/rag/answer.py`

```python
except groq.RateLimitError:
    return api_response(429, "The LLM's rate limit was reached, try again in a minute")
except (groq.APIError, EmptyAnswerError):
    return api_response(502, "The LLM could not answer right now")
```

The order matters: `RateLimitError` is a subclass of `APIError`. `check_llm` was added for `/health`.

### `app/main.py`

Handlers for FastAPI's validation and HTTP errors, and a last one for anything unexpected. Validation errors list the field and the problem in `data.errors`.

### `app/rag_pipeline.py`

The processing steps moved into `parse_and_store`, so `ingest_pdf` can clean up in one place.

### `app/embeddings/embeddings.py`

Added `check_model` for `/health`, and corrected the module docstring: the API now loads the model at startup.

## Concepts Introduced

**Autocommit.** Each statement is its own transaction unless you open one. JDBC connections start this way; psycopg does not.

**Exception handlers.** Like Spring's `@ControllerAdvice`: one place that turns an exception into a response.

**502 Bad Gateway.** A service this app depends on failed, not the app itself.

## Framework Comparison

| Idea | FastAPI | Spring Boot | Laravel |
|---|---|---|---|
| Global error handling | `@app.exception_handler` | `@ControllerAdvice` | the exception handler |
| Health checks | a route with a `checks` dict | Actuator | a custom route |

## Testing Checklist

Run through FastAPI's test client, with Groq errors forced:

| Case | Result |
|---|---|
| `/health` | 200, all three checks up |
| Unknown URL, wrong method | 404, 405 |
| Bad id, empty question | 422 with field errors |
| Not a PDF, broken PDF | 400, 422 |
| Embedding forced to fail | 500, no file left |
| Upload `test1.pdf` | 201, 112 chunks visible to a second connection |
| Same file again | 200 |
| Forced rate limit, forced connection error | 429, 502 |
| Real question | 200 |
| Delete | 200, file removed |

The simultaneous upload case was not tested.

## Interview Questions

**1. Why could the API report success for data that was not saved?**
The commit happened in a dependency's exit code, which ran after the response. If it failed, the client had already been told it worked.

**2. Why not hold one transaction for the whole request?**
Parsing and embedding take a long time, and the database work that must be atomic is only the insert.

## Key Lesson

> Say "saved" only after the commit.
