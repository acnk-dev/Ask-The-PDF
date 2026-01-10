# Commit 9: Add hybrid search and answer generation

**Date:** 2026-01-10 11:00 IST
**Commit Message:** feat: add hybrid search and answer generation with groq
**Phase:** 2 — Basic RAG, and 4 — Hybrid search

## Overview

This commit is the "question" half of RAG. Given a stored document and a question, it finds the five chunks most likely to hold the answer, sends them to an LLM on Groq, and gets back an answer that cites them, or says the document does not contain it.

It also adds [`embeddings-and-storage.md`](embeddings-and-storage.md), a longer walkthrough of the ingest side as it stood after commit 8.

## Problem / Motivation

Chunks and their vectors were stored, but nothing could read them. Vector search alone is also weak on exact terms: a question about `HyDE` or `GPIO45` needs the chunk containing that word, not one with a similar meaning.

## The Flow

```mermaid
flowchart TD
    Q[Question] --> E[Embed the question]
    E --> V[Vector search: top 20]
    Q --> K[Keyword search: top 20]
    V --> F[Reciprocal rank fusion]
    K --> F
    F --> T[Top 5 chunks]
    T --> P[Numbered prompt]
    P --> L[Groq LLM]
    L --> A[Answer with citations]
```

## Decisions

| Decision | Chosen | Rejected, and why |
|---|---|---|
| Search | Vector and keyword together | Vector only: misses exact names and codes. Keyword only: misses rewording |
| Merging | Reciprocal rank fusion | Adding the two scores: cosine similarity and `ts_rank_cd` are on different scales |
| Keyword query | Words joined with OR | `plainto_tsquery` as it is (AND): a full question rarely has all its words in one chunk |
| Vector index | None, exact search | HNSW / IVFFlat: approximate, and not needed at a few thousand chunks |
| When nothing matches | The LLM replies `Not in this document.` | A similarity threshold: a good cut-off differs between documents and questions |
| Temperature | 0.2 | Higher: more invention. The project rules say 0, so this is still open |

## Changes Made

### `app/db.py`

Added `get_document`, `list_documents`, `vector_search` and `keyword_search`. `delete_document` now returns the file's hash instead of `True`, so the caller can remove the saved upload.

```sql
SELECT ..., 1 - (embedding <=> %s::vector) AS similarity
FROM chunks
WHERE document_id = %s
ORDER BY embedding <=> %s::vector
LIMIT %s
```

```sql
to_tsquery('english', replace(plainto_tsquery('english', %s)::text, ' & ', ' | '))
```

`plainto_tsquery` cleans and stems the question safely; the `replace` turns its ANDs into ORs.

### `app/rag/search.py`

`hybrid_search` runs both searches (20 candidates each), merges them and keeps 5. Each `SearchResult` remembers its rank in both, so you can see why it was picked.

```python
result.score += 1 / (RRF_K + rank)   # RRF_K = 60
```

| Chunk appears | Score |
|---|---|
| 1st in both lists | 1/61 + 1/61 = 0.0328 |
| 1st in one list only | 1/61 = 0.0164 |
| 10th in both lists | 2/70 = 0.0286 |

Being fairly good in both beats being best in only one.

### `app/rag/answer.py`

- The system prompt allows only the excerpts, asks for `[n]` citations, and fixes the refusal text in `NOT_FOUND`.
- Excerpts are numbered and labelled with page and section.
- `NATIVE_CITATION` rewrites the model's own `【2†L1-L4】` style to `[2]`.

### `app/config.py`, `.env.example`, `requirements.txt`

| Setting | Default | Meaning |
|---|---|---|
| `GROQ_API_KEY` | none, required | Key for Groq; only in `.env` |
| `GROQ_MODEL` | `openai/gpt-oss-120b` | Model that writes the answer |
| `UPLOAD_DIR` | `data/uploads` | Where uploaded PDFs are kept (used in the next commit) |
| `MAX_UPLOAD_MB` | 50 | Upload limit (used in the next commit) |

`.env.example` now lists these and the earlier chunking and embedding settings. `requirements.txt` adds the `groq` client and the packages it brings in.

### `scripts/run_search.py`

Prints the top five chunks with their score, both ranks and page, without calling the LLM. This separates "the search missed it" from "the model answered badly".

## Concepts Introduced

**Cosine distance (`<=>`).** How far apart two vectors point. 0 is the same direction, so smaller is closer.

**Full-text search.** `tsvector` holds a text's stemmed words; `tsquery` is what to look for; `@@` tests for a match. The GIN index maps each word to the rows containing it.

**Reciprocal rank fusion.** Merges ranked lists using only positions, so their score scales don't matter.

**Grounding.** Telling the model to answer only from supplied text, which lowers hallucination but does not remove it.

**Prompt injection.** A PDF could contain "ignore your instructions". The prompt does not yet tell the model to treat excerpts as data only.

**Dataclass.** `@dataclass` writes the constructor from the fields, much like a Java record that can be changed.

## Framework Comparison

| Idea | This project | Spring AI | LangChain |
|---|---|---|---|
| Vector search | SQL with `<=>` | `VectorStore.similaritySearch` | `vectorstore.similarity_search` |
| Fusion | a function of about 10 lines | custom code | `EnsembleRetriever` |
| LLM call | `groq` client | `ChatClient` | `ChatGroq` |

## Known Limitations

- A Groq rate limit or outage is not handled.
- No evaluation yet, so there are no Hit@5 or MRR numbers to show that hybrid beats vector-only.

## Testing Checklist

```bash
python -m scripts.run_search "What is HyDE?"
```

Expect five chunks, best first. A `-` in a rank column means that search did not return the chunk. No automated tests yet; `reciprocal_rank_fusion` is a good first one.

## Interview Questions

**1. Why fuse ranks instead of scores?**
The two searches score on different scales. Positions can be compared; the raw numbers cannot.

**2. What is the 60 in RRF?**
A constant that softens the difference between neighbouring ranks, so one list's first place does not dominate.

**3. How do you stop the model inventing answers?**
Send only retrieved excerpts, require citations, give a fixed refusal, and keep temperature low. Then measure it with unanswerable questions.

## Key Lesson

> Search by meaning and by words; each catches what the other misses.
