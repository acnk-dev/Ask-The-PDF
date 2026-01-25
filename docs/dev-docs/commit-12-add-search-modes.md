# Commit 12: Add selectable vector, keyword and hybrid search

**Date:** 2026-01-25 11:00 IST
**Commit Message:** feat: add selectable vector, keyword and hybrid search
**Phase:** 3 — Evaluation (groundwork)

## Overview

Search can now run as `vector`, `keyword` or `hybrid`. This is the framework for benchmarking: the same questions can be run in each mode and compared, and later against reranking.

## Problem / Motivation

Search was always hybrid, so there was no way to show whether hybrid is better than vector search alone. That claim needs numbers.

## The Flow

```mermaid
flowchart TD
    Q[Question] --> M{Search mode}
    M -- vector or hybrid --> V[Vector search]
    M -- keyword or hybrid --> K[Keyword search]
    V --> F[Reciprocal rank fusion]
    K --> F
    F --> T[Top 5 chunks]
```

## Decisions

| Decision | Chosen | Rejected, and why |
|---|---|---|
| Choosing the mode | `SEARCH_MODE` setting, and an argument to `search_chunks` | A field in the ask request: clients have no reason to pick |
| One list only | Still goes through RRF, which keeps its order | Separate code per mode: three paths to keep in step |
| Bad value | `Literal` type, so the app does not start | A plain string: a typo would surface on the first question |

## Changes Made

### `app/config.py` and `.env.example`

```python
search_mode: Literal["vector", "keyword", "hybrid"] = "hybrid"
```

### `app/rag/search.py`

`hybrid_search` became `search_chunks(conn, document_id, question, mode)`. Keyword mode does not embed the question.

### `app/rag_pipeline.py`

Passes `settings.search_mode`.

### `scripts/run_search.py`

New `--mode` option, defaulting to the setting.

## Concepts Introduced

**Baseline.** The simple version that others are measured against; here, vector search only.

**`Literal` type.** Limits a value to the listed strings, like a Java enum. Pydantic checks it when settings load.

## Framework Comparison

| Idea | This project | Spring Boot | Laravel |
|---|---|---|---|
| Restricted setting | `Literal` | enum in `@ConfigurationProperties` | a config value checked by hand |

## Testing Checklist

```bash
python -m scripts.run_search "What is HyDE?" --mode vector
python -m scripts.run_search "What is HyDE?" --mode keyword
python -m scripts.run_search "What is HyDE?" --mode hybrid
```

In `vector` mode the keyword column is all `-`, and the reverse in `keyword` mode. No benchmark has been run yet.

## Interview Questions

**1. Why keep vector-only search if hybrid is the default?**
It is the baseline. Without it there is nothing to show hybrid improves on.

**2. What does RRF do with a single list?**
Scores fall with rank, so the order stays the same.

## Key Lesson

> Keep the old way switchable, or you cannot measure the new one.
