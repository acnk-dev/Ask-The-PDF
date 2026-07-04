# Commit 15: Add the evaluation runner for search and answers

**Date:** 2026-07-04 15:00 IST
**Commit Message:** test: add evaluation runner for search and answers
**Phase:** 3 — Evaluation

## Overview

A script that runs the question set and writes a Markdown report. It has two levels: search only, which compares all three modes without the LLM, and answers, which asks Groq in one mode.

## Problem / Motivation

Hybrid search was built on the expectation that it beats vector search. This measures it. On this question set it did not.

## The Flow

```mermaid
flowchart TD
    Q[46 questions] --> A{--answers?}
    A -- no --> S[Search in all three modes]
    S --> R1[Hit@5, Hit@20, MRR@5]
    A -- yes --> B[Search in one mode]
    B --> L[Ask Groq]
    L --> V[Verdict per question]
```

## Decisions

| Decision | Chosen | Rejected, and why |
|---|---|---|
| Two levels | Search alone, then answers | Answers only: slow, rate limited, and hides whether search or the model failed |
| Rate limit | Batches of 3 with a 60 s pause, up to 3 attempts | Sending all at once: the free tier rejects it |
| A failed call | Recorded as `error`, and the run continues | Stopping: one failure would waste the run |
| Output | A Markdown file in `data/test-outputs/` | Console only: nothing to compare later |

## Changes Made

### `scripts/benchmarking/run_eval.py`

It asks `search_chunks` for 20 results to measure Hit@20, using the `top_k` argument (added with the search modes in commit 12). The app still gets 5.

```bash
python -m scripts.benchmarking.run_eval                          # search only
python -m scripts.benchmarking.run_eval --answers --mode vector  # about 15 minutes
python -m scripts.benchmarking.run_eval --pdf test2.pdf          # one PDF
```

## Results

### Search only, 40 answerable questions

| Mode | Hit@5 | Hit@20 | MRR@5 |
|---|---|---|---|
| vector | 95% | 100% | 0.801 |
| keyword | 65% | 92% | 0.429 |
| hybrid | 90% | 100% | 0.733 |

### Hit@5 by question type

| Type | Questions | vector | keyword | hybrid |
|---|---|---|---|---|
| direct | 6 | 100% | 67% | 100% |
| paraphrased | 11 | 91% | 55% | 91% |
| rare_term | 7 | 100% | 86% | 100% |
| number | 8 | 100% | 38% | 62% |
| table | 8 | 88% | 88% | 100% |

### Answers, 46 questions (`openai/gpt-oss-120b`)

| Result | vector | hybrid |
|---|---|---|
| Cites an expected page | 37 | 34 |
| Correct refusal (of 6) | 6 | 6 |
| Cites other pages only | 2 | 2 |
| Wrongly refused | 1 | 4 |

Keyword mode was not run for answers.

### Where it failed

| Question | vector | hybrid |
|---|---|---|
| What problems does Naive RAG have? | other pages | other pages |
| How long to respond to a data access request? | other pages | other pages |
| Peak current, 802.11b at 1 Mbps? | refused | answered |
| Which methods use FactoidWiki? | answered | refused |
| Maximum fine for infringing rights? | answered | refused |
| How many GPIOs? | answered | refused |
| Maximum CPU clock speed? | answered | refused |

Three of hybrid's refusals follow from search: the expected page dropped from rank 1, 5 and 3 (vector) to 6, 11 and 6 (hybrid), outside the five excerpts. In the FactoidWiki case the page was at rank 2 and the model still refused.

## What the Numbers Say

- Vector search is better overall on this set.
- Keyword search is weak on number questions, and with equal weight in the fusion it pulls good results down.
- Hybrid helps on table questions, by one question out of eight.
- Every expected page is in the top 20 for vector and hybrid, so the remaining problem is ordering. Reranking is the next thing to measure.

## Limits

- One question is 2.5 points of Hit@5, so small gaps mean little.
- Each answer mode ran once.
- A right page does not prove a right answer.
- Three PDFs are not every kind of PDF.

The default is still `SEARCH_MODE=hybrid`.

## Concepts Introduced

**Ablation.** Turning one part off to see what it contributes, here keyword search.

**Rate limiting and `retry-after`.** A 429 response says how long to wait before trying again.

## Framework Comparison

Like a Spring `CommandLineRunner` or a Laravel Artisan command that writes a report.

## Testing Checklist

Upload `test1.pdf`, `test2.pdf` and `test3.pdf` first, then run the search evaluation. It should print three rows. The PDFs and reports are in `data/`, which is not committed.

## Interview Questions

**1. Did hybrid search improve your results?**
No. Vector alone got Hit@5 of 95% against 90%. Keyword matches hurt number questions.

**2. What would you try next?**
Reranking the top 20, and giving keyword search less weight, each measured on the same questions.

## Key Lesson

> Measure before believing an improvement.
