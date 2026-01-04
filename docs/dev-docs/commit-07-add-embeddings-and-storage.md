# Commit 7: Add embeddings and store chunks in PostgreSQL

**Commit Hash:** `6d6282b`
**Date:** 2026-01-04 10:30 IST
**Commit Message:** feat: add embeddings and store chunks in postgres
**Phase:** 1 — Ingest (embed and store)

## Overview

This commit adds the last two steps of ingesting a PDF: turning each chunk into a vector, and saving the document with its chunks in PostgreSQL. It also tidies the web layer, moving the endpoints into a router and the response helper into `app/helpers/`.

## Problem / Motivation

Chunks only lived in memory. To search them, each needs a vector, and both need to be stored so a PDF is processed once and queried many times.

As the app gains endpoints, keeping them all in `main.py` would make that file hard to read.

## The Ingest Pipeline

```mermaid
flowchart LR
    A[PDF] --> B[read_pdf]
    B --> C[make_chunks]
    C --> D[embed_passages]
    D --> E[insert_document]
    E --> F[(PostgreSQL)]
```

The script that runs these steps end to end is not part of this commit.

## The Tables

```mermaid
erDiagram
    documents ||--o{ chunks : has
    documents {
        uuid id PK
        text filename
        text sha256 "unique"
        int page_count
        int chunk_count
        jsonb parse_report
        timestamptz created_at
    }
    chunks {
        bigint id PK
        uuid document_id FK
        int chunk_index
        int page_number
        text section
        text content
        vector embedding "1024"
        tsvector search "generated"
    }
```

## Decisions

| Choice | Alternative | Trade-off |
|---|---|---|
| `sentence-transformers` (on PyTorch) | `fastembed` (ONNX, no PyTorch) | Chosen as the library used in the earlier version of this project. It can use a GPU. The cost is a much larger install: PyTorch and NVIDIA CUDA packages |
| `BAAI/bge-large-en-v1.5` | A smaller model | 1024 dimensions and good retrieval, but about 1.3 GB and slow on a CPU |
| Device from a setting, `None` by default | Fixed to CPU or GPU | `None` uses a GPU if there is one, so the same code runs on both |
| Normalise vectors to length 1 | Store raw vectors | Makes cosine distance well behaved, as BGE recommends |
| Instruction on questions only | On questions and passages | BGE's recommendation for searching passages with short questions |
| Plain SQL with psycopg 3 | An ORM | The vector and full-text SQL is what there is to learn |
| Tables created by `create_tables()` | Numbered migration files | Simple to run. The cost: `CREATE TABLE IF NOT EXISTS` never changes an existing table, so a later column change needs a manual step or migrations |
| No vector index | IVFFlat or HNSW | Exact search is fast at this size and never misses |
| GIN index on a generated `tsvector` | Build keyword data later | Ready for hybrid search, and filled by PostgreSQL itself |
| Vector sent as text, `%s::vector` | The `pgvector` Python package | One small function instead of another dependency |
| Unique `sha256` | Compare file names | Names repeat; the same bytes always give the same hash |
| Endpoints in an `APIRouter` | All in `main.py` | `main.py` now only builds the app |

## Changes Made

| File | Change |
|---|---|
| `app/embeddings/embeddings.py` | `load_model`, `embed_passages`, `embed_query` |
| `app/db.py` | Table definitions and `create_tables`, `find_document_by_hash`, `insert_document`, `delete_document` |
| `app/config.py` | `embedding_model` and `embedding_device` |
| `app/api/routes.py` | `/ping` and `/health`, moved from `main.py` |
| `app/main.py` | Includes the router; keeps lifespan and error handlers |
| `app/helpers/responses.py` | Moved from `app/responses.py`, unchanged |
| `requirements.txt` | `sentence-transformers` and what it needs |

### Settings

```python
embedding_model: str = "BAAI/bge-large-en-v1.5"
embedding_device: str | None = None   # None: GPU if available, else CPU; or "cpu" / "cuda"
```

`.env.example` was not updated in this commit.

### `app/db.py` — all or nothing

```python
with conn.transaction():            # any failure keeps nothing
    cur.execute("INSERT INTO documents ... RETURNING ...")
    cur.executemany("INSERT INTO chunks ... VALUES (%s, %s, %s, %s, %s, %s::vector)", rows)
```

A document can never be left with only some of its chunks. `executemany` sends the rows together instead of one round trip each.

### Packages added

| Package | Why |
|---|---|
| `sentence-transformers` | Loads and runs the embedding model |
| `torch`, `triton`, `nvidia-*`, `cuda-*` | PyTorch and its GPU support |
| `transformers`, `tokenizers`, `safetensors`, `huggingface_hub`, `hf-xet` | Model code, tokenizer, weight files and download |
| `scikit-learn`, `scipy`, `joblib`, `threadpoolctl`, `narwhals` | Used by `sentence-transformers` |
| `sympy`, `mpmath`, `regex`, `tqdm`, `filelock`, `fsspec` and the rest | Indirect dependencies of the above |

## Concepts Introduced

**Embedding.** A list of numbers (here 1024) that stands for the meaning of a text. Texts with similar meaning get vectors that point in similar directions.

**Cosine distance (`<=>`).** How far apart two directions are: 0 means the same, larger means less alike. Search returns the smallest distances.

**Token.** The unit a model reads, a word or part of a word. BGE-large reads at most 512; anything after that is silently ignored.

**`tsvector` and GIN.** A `tsvector` is text reduced to normalised words. A GIN index maps each word to the rows containing it, like the index of a book.

**Generated column.** A column PostgreSQL computes from other columns on every write.

**Module-level model.** The model is slow to load, so it is loaded once by `load_model()` and reused, like the connection pool. The API does not load it yet.

**`APIRouter`.** A group of routes defined in their own module and added to the app with `include_router`.

## Framework Comparison

| Idea | FastAPI / Python | Spring Boot | Laravel | Express |
|---|---|---|---|---|
| Route groups | `APIRouter` | `@RestController` | route groups | `express.Router` |
| Transaction | `with conn.transaction()` | `@Transactional` | `DB::transaction` | `BEGIN` / `COMMIT` with `pg` |
| Parameterised SQL | `%s` | `PreparedStatement` | query bindings | `$1` |
| Embeddings | `sentence-transformers` | Spring AI `EmbeddingModel` | an HTTP API or a package | `@huggingface/transformers` |

## Known Issue

Chunks are sized in characters, but the model's limit is in tokens. Tables full of numbers and symbols use many more tokens per character than prose. On the four test PDFs, 13 of 1,711 chunks were over 512 tokens (the longest was 774), so their ends were not embedded. The estimate in commit 6 that all chunks would fit was wrong. The fix follows in the next commit.

## Testing Checklist

```bash
source .venv/bin/activate
uvicorn app.main:app --reload
curl -i http://127.0.0.1:8000/ping
curl -i http://127.0.0.1:8000/health
```

Expected: 200 from both, with `pgvector` 0.6.0 in the health response.

Measured on `test1.pdf`, on the CPU:

| Step | Result |
|---|---|
| Chunks embedded | 111, in 47.5 s |
| Stored | 0.10 s |
| "What is Naive RAG?" | Top 3 from section "A. Naive RAG", distance 0.33 to 0.38 |
| "How is retrieval quality evaluated?" | Top 3 from page 12, evaluation sections, distance about 0.24 |

GPU timings were not measured. No automated tests yet.

## Interview Questions

**1. Why normalise embeddings?**
With length 1, only direction matters, so cosine distance compares meaning and not text length.

**2. Why insert the document and chunks in one transaction?**
So a crash halfway cannot leave a document that looks complete but is missing chunks.

**3. Why store a hash of the file?**
It identifies identical uploads whatever their name, and a unique constraint stops duplicates even if two requests arrive together.

## Key Lesson

> A limit measured in tokens cannot be guaranteed by counting characters. Count what the model counts.
