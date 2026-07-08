# Commit 16: Add cross-encoder reranking and benchmark it

**Date:** 2026-07-08 11:30 IST
**Commit Message:** feat: add cross-encoder reranking and benchmark it
**Phase:** 6 — Reranking

## Overview

Search still finds 20 candidates, but a cross-encoder (`BAAI/bge-reranker-v2-m3`) now reads each one together with the question and re-sorts them before the top 5 go to the LLM. It is on by default. The full story, with the per-question analysis, is in [`docs/articles/retrieval-and-reranking.md`](../articles/retrieval-and-reranking.md).

## Problem / Motivation

The last evaluation showed Hit@20 of 100% for vector search but Hit@5 of 95%, and 90% for hybrid. The right chunk was always among the candidates; it was sometimes ranked too low to reach the LLM. That is an ordering problem, which is what a reranker fixes.

## The Flow

```mermaid
flowchart LR
    Q[Question] --> S[Search: top 20]
    S --> R{RERANK?}
    R -- on --> C[Cross-encoder scores 20 pairs]
    C --> T[Top 5]
    R -- off --> T
    T --> L[LLM]
```

## Decisions

| Decision | Chosen | Rejected, and why |
|---|---|---|
| Model | `bge-reranker-v2-m3` (about 2.2 GB) | `bge-reranker-base`: scored a textbook answer about LLMLingua at 0.48 and pushed the right chunk out of the top 5 |
| Where to sort | In `search.py`, after RRF | In the pipeline: scripts and the evaluation would not get it |
| What the model reads | The chunk text | Heading plus text: not tried yet |
| Switch | `RERANK`, default on | Always on: nothing to compare against, and slow without a GPU |
| Loading | Once at startup, skipped when off | On the first question: that request would pay for it |

## Changes Made

| File | Change |
|---|---|
| `app/rag/reranker.py` | New: loads the model and scores (question, chunk) pairs, 512 tokens at most |
| `app/rag/search.py` | `search_chunks` takes `rerank`; results carry `rerank_score` |
| `app/config.py` | `RERANK` and `RERANK_MODEL` |
| `app/main.py` | Loads the reranker at startup when on |
| `app/rag_pipeline.py` | Passes the setting; sources include `rerank_score` |
| `frontend/` (two files) | Each source shows its reranker score as `R0.78` |
| `scripts/run_search.py` | `--rerank` / `--no-rerank`, and a score column |
| `scripts/debug_rerank.py` | New: shows what the reranker reads and the scores it gives |
| `scripts/benchmarking/run_eval.py` | Compares six setups and times each one |

```python
candidates = reciprocal_rank_fusion(vector_rows, keyword_rows)[:CANDIDATES]
if rerank:
    candidates = rerank_results(question, candidates)
return candidates[:top_k]
```

## Results

### Search, 40 answerable questions

| Setup | Hit@5 | Hit@20 | MRR@5 | ms |
|---|---|---|---|---|
| vector | 95% | 100% | 0.801 | 27 |
| keyword | 65% | 92% | 0.429 | 2 |
| hybrid | 90% | 100% | 0.733 | 18 |
| vector + rerank | 98% | 100% | 0.902 | 241 |
| keyword + rerank | 82% | 92% | 0.745 | 201 |
| hybrid + rerank | 98% | 100% | 0.878 | 247 |

Times are per question on a GPU. Hit@20 cannot change, because reranking only reorders the 20.

### Answers, 46 questions

| Result | vector | hybrid | vector + rerank | hybrid + rerank |
|---|---|---|---|---|
| Cites an expected page | 37 | 34 | 39 | 38 |
| Correct refusal (of 6) | 6 | 6 | 6 | 6 |
| Cites other pages only | 2 | 2 | 1 | 2 |
| Wrongly refused | 1 | 4 | 0 | 0 |

These are the automatic checks. The article also grades each answer by hand.

## Limits

- One run per setup on 40 answerable questions, so a gap of one or two questions is noise.
- One question got worse: "fine-tune vs retrieval" fell from rank 2 to 6.
- The code default is still `SEARCH_MODE=hybrid`. The article picks vector + rerank as the default, so set `SEARCH_MODE=vector` to run that setup.

## Concepts Introduced

**Bi-encoder.** Question and chunk are embedded separately, so chunk vectors can be made at upload. Fast, but the chunk never sees the question.

**Cross-encoder.** Question and chunk go through the model together and come out as one score. More precise, but nothing can be computed in advance.

**Two-stage retrieval.** A cheap search for recall, then an expensive model for precision on a short list.

## Framework Comparison

Like filtering with an indexed SQL query and then sorting the few rows left by a costly score in application code (a Spring `Comparator`, a Laravel `sortByDesc`).

## Testing Checklist

```bash
python -m scripts.run_search "What does LLMLingua do?" --mode vector --document <test1 id>
python -m scripts.benchmarking.run_eval        # six rows
python -m scripts.debug_rerank "What does LLMLingua do?" --document <test1 id>
```

The first should put the page 10 chunk at rank 1 with a score near 0.78. The first start downloads the model.

## Interview Questions

**1. Why not run the cross-encoder over every chunk?**
It needs the question, so nothing can be precomputed. Scoring 20 pairs takes about 0.2 s; scoring hundreds per question would take seconds.

**2. When does a reranker not help?**
When the right chunk is not among the candidates. It reorders; it does not search.

**3. How did you know the first model was the problem?**
Batched and single scores matched, nothing was cut off, and it was unsure about a made-up perfect answer.

## Key Lesson

> Hit@20 against Hit@5 tells you whether to fix the search or the ordering.
