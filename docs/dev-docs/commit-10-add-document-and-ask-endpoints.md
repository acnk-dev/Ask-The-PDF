# Commit 10: Add document and ask endpoints

**Date:** 2026-01-10 11:15 IST
**Commit Message:** feat: add document upload, list, delete and ask endpoints
**Phase:** 2 — Basic RAG, and 5 — Finish (upload and delete)

## Overview

This commit puts the whole app behind a REST API: upload a PDF, list what is stored, ask a question about one, and delete it. A new `rag_pipeline.py` holds the two jobs, ingest and ask, so routes only check input and shape responses.

## Problem / Motivation

Everything worked only from scripts. A client needs HTTP endpoints, and the steps need one home that does not depend on FastAPI.

## Endpoints

| Method and path | Does | Responses |
|---|---|---|
| `POST /documents` | Upload and ingest a PDF | 201 stored, 200 already uploaded, 400 not a PDF, 413 too large, 422 unreadable or no text |
| `GET /documents` | List documents, newest first | 200 |
| `DELETE /documents/{id}` | Delete document, chunks and file | 200, 404 |
| `POST /documents/{id}/ask` | Answer a question | 200, 404 |

A database that is down gives 503 on all of them.

## Ingest Flow

```mermaid
flowchart TD
    U[Upload] --> S{Size and PDF bytes OK?}
    S -- no --> R[400 or 413]
    S -- yes --> H{Hash already stored?}
    H -- yes --> D[200 with the stored document]
    H -- no --> F[Save file by hash]
    F --> P[Parse and chunk]
    P -- no text --> E[422, file removed]
    P --> M[Embed and store]
    M --> C[201]
```

## Ask Flow

```mermaid
sequenceDiagram
    participant C as Client
    participant R as Route
    participant P as rag_pipeline
    participant DB as Postgres
    participant G as Groq
    C->>R: POST ask
    R->>P: ask_question
    P->>DB: document exists?
    P->>DB: hybrid search
    P->>G: excerpts and question
    G-->>P: answer
    P-->>R: answer, sources, seconds
    R-->>C: 200
```

## Decisions

| Decision | Chosen | Rejected, and why |
|---|---|---|
| Where the steps live | `rag_pipeline.py`, no FastAPI imports | Inside routes: scripts could not reuse it |
| Ingest | During the request | Background task with a status column: the client would have to poll. Still an option for large PDFs |
| Duplicates | SHA-256 of the bytes | Filename: the same file can be renamed |
| Upload file name | The hash | The client's filename: could collide or contain path tricks |
| Type check | First bytes are `%PDF-` | The extension or content type: the client controls both |
| Routes | Plain `def` | `async def`: parsing, embedding and psycopg block the event loop |
| Errors | Custom exceptions turned into status codes | Returning `None`: hides the reason |

## Changes Made

### `app/rag_pipeline.py`

`ingest_pdf` returns the document, whether it is new, and the seconds per step. `ask_question` returns the answer, numbered sources (page, section, 300-character excerpt, both ranks) and timings. Source `[1]` is the same chunk the answer cites as `[1]`.

### `app/api/routes.py`

```python
class AskRequest(BaseModel):
    question: str = Field(min_length=1, max_length=1000)
```

`document_id: UUID` makes FastAPI reject a malformed id with 422 before the route runs. `jsonable_encoder` turns UUIDs and datetimes into JSON-friendly strings.

### `app/main.py`

Startup now creates the tables if missing and loads the embedding model once, so no request pays the loading time.

### `scripts/run_ask.py`

Asks a question from the terminal and prints the answer with its sources.

## Concepts Introduced

**Pydantic model as a request body.** FastAPI validates the JSON against it before calling the route.

**`UploadFile`.** A multipart file upload; needs the `python-multipart` package.

**`lifespan`.** Code before `yield` runs at startup, code after it at shutdown.

**Dependency with `yield`.** `Depends(db.get_conn)` lends a pooled connection to the request and takes it back afterwards.

## Framework Comparison

| Idea | FastAPI | Spring Boot | Laravel | Express |
|---|---|---|---|---|
| Body validation | Pydantic model | `@Valid @RequestBody` | `FormRequest` | zod or joi |
| File upload | `UploadFile` | `MultipartFile` | `$request->file()` | multer |
| Startup work | `lifespan` | `ApplicationRunner` | service provider | code before `listen` |

## Known Limitations

- Groq errors are not handled: a rate limit or outage gives a plain 500.
- The database commit in `get_conn` runs after the response is sent (FastAPI's default for `yield` dependencies), so a failed commit would still have reported success. This comes from reading the code and has not been reproduced.
- The same connection stays in a transaction while a PDF is parsed and embedded.
- If embedding or storing fails, the saved file stays in the upload folder.
- FastAPI's own 404 and 422 errors are not in the `api_response` shape.
- `/health` does not check the embedding model or Groq.

## Testing Checklist

```bash
uvicorn app.main:app --reload
curl -F "file=@data/test1.pdf" http://localhost:8000/documents
curl http://localhost:8000/documents
curl -X POST http://localhost:8000/documents/<id>/ask \
     -H "Content-Type: application/json" -d '{"question": "What is HyDE?"}'
curl -X DELETE http://localhost:8000/documents/<id>
```

All endpoints were tested by hand and gave correct answers. The interactive docs are at `/docs`. No automated tests yet.

## Interview Questions

**1. Why plain `def` routes?**
The work blocks. FastAPI runs plain `def` routes in a thread pool; blocking inside `async def` would stall every request.

**2. How do you avoid storing a PDF twice?**
A SHA-256 of the file, checked before any work and enforced by a unique column.

**3. What would you change for large files?**
Ingest in the background, store a status, and let the client poll for it.

## Key Lesson

> Keep routes thin: the same pipeline then serves the API, the scripts and, later, the tests.
