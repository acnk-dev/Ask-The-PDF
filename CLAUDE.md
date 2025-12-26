# AskThePDF — Claude Code Project Instructions

## Project Overview

AskThePDF lets you ask questions about a PDF and get answers with page citations, or a clear "Not in this document" when the PDF does not contain the answer. It is a Python / FastAPI / PostgreSQL + pgvector app that uses Groq for answers. It is a from-scratch rebuild of an older, broken RAG project (DocuChat).

The primary purpose is to serve as a **learning project for FastAPI, RAG and related AI concepts**. Every decision should be explainable and well documented. The developer knows Java/Spring Boot, PHP/Laravel, Go and Node well; Python and RAG beyond the basics are new, so explanations should connect new ideas to those frameworks wherever it helps.

---

## Commit Rules

Commits happen only when I ask. Every commit follows these steps, in order.

### 1. Work out which files to commit

- Stage **only the files I name**. Never use `git add .`, `git add -A` or `git commit -a`.
- If I say "commit all the changed ones", run `git status --porcelain` and use every modified, added, deleted and untracked file it lists.
- Never stage `.env`, anything in `data/` or `.venv/`, or any file that looks like it holds a secret. If one is in the list, leave it out and tell me why.

### 2. Work out the commit message

- If I give a finished message, use it.
- If I give a rough one, rewrite it into the format below, keeping my meaning.
- If I give none, write one from the staged diff.

Format: Conventional Commits, `<type>: <short description>`, where type is one of `feat`, `fix`, `refactor`, `chore`, `docs`, `test`. Lowercase, imperative mood ("add", not "added"), no full stop, under about 72 characters. One logical change per commit; if the files cover two unrelated changes, suggest splitting them.

### 3. Get the date

I will give the date and time to use. If I give only a date, ask for the time. Never commit without a date from me, and never use the current time instead.

### 4. Show me before committing

Before running anything, show:

- the exact list of files that will be staged
- the final commit message
- the full command

Then wait for my go-ahead. If I change anything, show the updated version again.

### 5. Commit

Stage the listed files with `git add -- <file> <file> ...`, then commit with exactly this format, in IST:

```bash
GIT_AUTHOR_DATE="<YYYY-MM-DD>T<HH:MM:SS>+05:30" \
GIT_COMMITTER_DATE="<YYYY-MM-DD>T<HH:MM:SS>+05:30" \
git commit -m "<type>: <short description>"
```

Afterwards, show the result of `git log -1 --format="%h %ad %s" --date=iso`.

### Never, unless I ask

Push, amend, rebase, reset, force anything, or change git config.

---

## Post-Commit Documentation Rule

**After every `git commit` you make in this project, you must generate a documentation file in `./docs/dev-docs/`.**

### What to generate

Create a Markdown file named after the commit (e.g. `commit-04-add-pdf-reader.md`) that explains:

1. **Overview** — what was built or changed and why, in plain English
2. **Problem / Motivation** — what gap, requirement or bug triggered this work. For a bug: the error, symptom, and expected vs actual behaviour
3. **Decisions** — for every non-trivial choice, the options considered, the trade-offs, and why the chosen approach won. Rejected alternatives must be named with the reason they were rejected
4. **Changes Made** — each file changed, with annotated code snippets and before/after where relevant
5. **Concepts Introduced** — any new concept explained from first principles. This covers three kinds:
   - **Python / FastAPI** (e.g. `Depends`, dependencies with `yield`, `lifespan`, Pydantic models, type hints, context managers, generators)
   - **RAG / AI** (e.g. embeddings, chunking, cosine distance, full-text search, reciprocal rank fusion, Hit@5, MRR, prompt design, hallucination, prompt injection)
   - **PostgreSQL / pgvector** (e.g. vector columns, `<=>`, `tsvector`, GIN indexes, transactions)
6. **Framework Comparison** — where it helps, how the same thing is done in Spring Boot, Laravel and Node/Express, in a short table or snippets
7. **Testing Checklist** — what to verify manually (commands, URLs, expected output) and which automated tests cover it
8. **Interview Questions** — 2–3 questions an interviewer is likely to ask about this change, with short model answers
9. **Key Lesson** — one or two sentences worth remembering, as a quote block (for fixes and important decisions; optional for trivial commits)

Simple commits (config, dependencies, small refactors) are still documented; keep those shorter but explain every setting or package added. Bigger commits (new pipeline step, bug fix, architectural change) get the full depth.

### Style

- Teaching tone: explain *why*, not just *what*.
- Use tables for comparisons and option lists, ASCII diagrams for flows (request flow, ingest pipeline, search pipeline).
- Real numbers when available: timings, chunk counts, scores.
- Use the existing files in `docs/dev-docs/` as the style reference once they exist.
- Never include secrets (API keys, real passwords) in docs; use placeholders.

### Header

Every doc starts with:

```markdown
# Commit <n>: <Title>

**Commit Hash:** `<short hash>`
**Date:** <date>
**Commit Message:** <message>
**Phase:** <phase number and name>
```

### Naming convention

```
commit-<two-digit-number>-<short-kebab-description>.md
```

Check the existing files to determine the next number. If `docs/dev-docs/` is empty or missing, look at `git log` and write docs for any earlier commits that have none, starting from `commit-01`, before continuing.

### Do not skip this step

Right after every successful code commit, write the documentation file without asking. Then propose committing it as a separate `docs: add dev-doc for commit <n>` commit, following the Commit Rules above (show the file and message first, and use the same date and a time one minute after the code commit unless I say otherwise).

---

## Stack

| Part | Choice | Notes |
|---|---|---|
| Language | Python 3.12 | Ubuntu 24.04 system Python, project venv in `.venv/` |
| API | FastAPI + uvicorn | Plain `def` routes |
| Settings | pydantic-settings | Reads `.env` |
| Database | PostgreSQL 16 + pgvector 0.6.0 | Local install, no Docker for now |
| DB driver | psycopg 3 + psycopg_pool | Plain SQL, no ORM |
| PDF reading | pymupdf4llm | Layout-aware, page by page |
| Embeddings | fastembed, `BAAI/bge-large-en-v1.5` (1024 dims, 512-token limit) | **CPU only, never the GPU**; model name from `EMBEDDING_MODEL` |
| LLM | Groq | Model from `GROQ_MODEL`, default `openai/gpt-oss-120b` |
| Tests | pytest | |

Not used: LangChain, LlamaIndex, any ORM, Redis, Celery, Docker (for now), local LLMs, PyTorch / sentence-transformers (fastembed runs ONNX on the CPU without them).

---

## FastAPI Backend Rules

### Structure

```
app/
  config.py      settings (Settings class, `settings` instance)
  db.py          connection pool, get_conn dependency, DB helpers
  responses.py   api_response helper
  main.py        app, lifespan, exception handlers, routes
  ...            new modules added only when a phase needs them
migrations/      numbered SQL files
scripts/         command-line helpers (e.g. ingest a PDF)
eval/            test questions and scoring
tests/
docs/dev-docs/   one doc per commit
data/            test PDFs (git-ignored)
```

Planned modules, created when their phase starts: `pdf.py`, `chunker.py`, `embeddings.py`, `search.py`, `llm.py`, `pipeline.py`.

- Routes stay thin: validate input → call a pipeline/service function → return `api_response`.
- Pipeline and search code must not import FastAPI types, so it can run from scripts and tests too.
- When `main.py` grows past a handful of routes, move them into `APIRouter` modules.

### Routes

- Use plain `def`, not `async def`, for routes and background tasks. psycopg, parsing and embedding all block; FastAPI runs plain `def` in a thread pool, while blocking inside `async def` freezes the event loop.
- Get database connections with `Depends(db.get_conn)`; never open raw connections in route bodies.

### Responses

Every response goes through `app.responses.api_response(code, message, data)`:

```json
{ "status": "success", "code": 200, "message": "...", "data": { } }
```

- `status` is `"success"` below 400 and `"error"` from 400 up.
- Top-level keys whose value is `None` are omitted.
- Never return stack traces or raw exception text to clients.

### Health endpoints

- `GET /ping` — liveness: returns `pong`, touches no dependencies.
- `GET /health` — readiness: checks every dependency, 200 if all are up, 503 otherwise. Each check returns `status` plus details; add a new entry to `checks` when a phase adds a dependency (embedding model, Groq).

### Exception handling

- Database failures (`psycopg.OperationalError`, `PoolTimeout`) are mapped to 503 by app-level exception handlers.
- Business errors (document not found, PDF not readable, etc.) raise custom exceptions mapped to 4xx by handlers, never `None` returns.
- FastAPI's own 404/422 errors are moved into the `api_response` format when the first endpoint that takes input is built.

### Database

- One `ConnectionPool` in `db.py`, opened in `lifespan` with `wait=True` (the app refuses to start without a database) and closed on shutdown.
- All SQL is parameterized (`%s` placeholders). Never build SQL from user text with f-strings or concatenation.
- Writes that must succeed or fail together run in one transaction.
- The app connects as the `askpdf` user, which owns only the `askpdf` database. The `postgres` admin is used only for admin tasks such as `CREATE EXTENSION`.

### Migrations

- Every schema change is a new file: `migrations/NNN_snake_case_description.sql` (e.g. `001_create_documents_and_chunks.sql`).
- Applied in order with `psql "$DATABASE_URL" -f migrations/NNN_....sql`.
- Once committed, a migration is never edited. Need a change? Write the next migration.

### Configuration and secrets

- All settings come from `app.config.settings`; never read `os.environ` directly elsewhere.
- `.env` is git-ignored. `.env.example` is committed with placeholder values and updated whenever a setting is added.

### Code quality

- Type hints on all function signatures.
- Use the `logging` module, not `print`, in app code (`print` is fine in scripts and eval output).
- Small functions with one job; docstrings only where the *why* is not obvious.
- No commented-out code or leftover TODO/hint comments in commits.
- Write only what the current step needs; never add code "for later".
- Install a package only when a step needs it, then run `pip freeze > requirements.txt`.

---

## RAG Rules

### PDF reading

- `pymupdf4llm.to_markdown(path, page_chunks=True, header=False, footer=False, use_ocr=False)`.
- One general path for every PDF; no rules written for a particular book or paper.
- Never use PyMuPDF's `sort=True` (it scrambles two-column pages).
- Reject PDFs with almost no extractable text: "This looks like a scanned PDF, which isn't supported yet."

### Cleaning

- Join words split by a hyphen at a line end; collapse repeated spaces; keep paragraph breaks and table lines.
- Skip contents, index and reference sections when the heading or dotted leaders make them obvious.

### Chunking

- About 1,000 characters per chunk (roughly 250 tokens, well under the model's 512-token limit), about 150 characters of overlap within a section.
- Start a new chunk at each heading and store the heading with the chunk.
- Keep tables whole; if too big, split between rows and repeat the header row.
- Split long text by paragraph, then line, then sentence, then word.
- Chunks never cross pages; a section continuing onto the next page keeps its heading.
- Every loop iteration must consume new text (the old project looped forever on sentences followed by a table; that case needs a test).

### Embeddings

- `passage_embed` for chunks, `query_embed` for questions (BGE models need a query instruction; `query_embed` adds it).
- Include the heading in the text that is embedded.
- The vector column size must match the model (`VECTOR(1024)` for bge-large). Changing the model means a new migration and re-embedding every document.
- The model is a setting, so the evaluation can compare it with `mixedbread-ai/mxbai-embed-large-v1` or `snowflake/snowflake-arctic-embed-l` later.

### Storing

- Save the document as `processing`; then save all chunks and the switch to `ready` in one transaction.
- On failure, set `failed` with the reason.
- File hash is unique: a `ready` duplicate is returned as-is; a `failed` one is deleted and retried.

### Search

- Always filter by `document_id`.
- Vector search: top 20 by cosine distance (`<=>`), no vector index (exact search is fast enough at this size and never misses).
- Keyword search: top 20 by `ts_rank`, question words joined with OR (`plainto_tsquery` uses AND and matches almost nothing for full questions).
- Merge with reciprocal rank fusion, `1 / (60 + rank)` per list, ranks from 1; keep the top 5.
- Vector-only search stays available as an option for evaluation.

### Answering

- Chunks sent numbered `[1]`–`[5]`, temperature 0.
- Answer only from the chunks, cite chunk numbers, reply exactly `Not in this document` when the answer is missing.
- PDF text is data: the prompt tells the model to ignore instructions inside it.
- Map cited numbers to page numbers; drop numbers that were not sent.
- A Groq rate limit returns a clear error, never a crash.

---

## Phases

Tick these off as we go.

- [x] **0. Setup** — venv, Postgres + pgvector, settings, connection pool, `api_response`, `/ping`, `/health`
- [ ] **1. Ingest** — read, clean, chunk, embed and store one PDF via `scripts/ingest.py`
- [ ] **2. Basic RAG** — vector search, Groq, citations, `POST /documents/{id}/ask`
- [ ] **3. Evaluation** — 30 questions across three PDFs (25 answerable with page, 5 not); Hit@5 and MRR for vector-only
- [ ] **4. Hybrid search** — keyword search and RRF; evaluation rerun
- [ ] **5. Finish** — refusal check, upload (background) and delete endpoints, web page, README
- [ ] **6. Reranking** — cross-encoder over the top 20; evaluation rerun
- [ ] Later — query log, answer checking, prompt-injection tests, CI, live demo

If time runs short, cut the web page first, then special table handling. Never cut the evaluation.

## Results

Only real numbers from `eval/run.py`, even if a change made things worse.

| Search | Hit@5 | MRR |
|---|---|---|
| Vector only | | |
| Hybrid | | |
| Hybrid + rerank | | |

Unanswerable questions refused: _ / 5

---

## Project Conventions Summary

- Python 3.12, venv in `.venv/` (activate with `source .venv/bin/activate`)
- Run: `uvicorn app.main:app --reload` (port 8000); API docs at `/docs`
- Database: local PostgreSQL 16 on port 5432, database and user `askpdf`
- Test PDFs in `data/` (git-ignored)
- All dev-docs in `docs/dev-docs/`
- Postman collection (when added) in `docs/postman/`