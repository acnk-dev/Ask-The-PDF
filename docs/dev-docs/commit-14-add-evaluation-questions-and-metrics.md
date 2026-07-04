# Commit 14: Add evaluation questions and scoring metrics

**Date:** 2026-07-04 11:00 IST
**Commit Message:** test: add evaluation questions and scoring metrics
**Phase:** 3 — Evaluation

## Overview

A fixed set of questions with known answers, and the functions that score a result against them. The script that runs them is the next commit.

## Problem / Motivation

Judging search by trying a few questions says little, and cannot compare two approaches. The same questions, scored the same way, can.

## The Question Set

`scripts/benchmarking/eval_questions.json`: 46 questions over three PDFs.

| PDF | Answerable | Not in the document |
|---|---|---|
| `test1.pdf` (RAG survey) | 18 | 2 |
| `test2.pdf` (GDPR) | 10 | 2 |
| `test3.pdf` (ESP32-S3 datasheet) | 12 | 2 |

| Type | Questions | Tests |
|---|---|---|
| `direct` | 6 | wording close to the document |
| `paraphrased` | 11 | meaning, in different words |
| `rare_term` | 7 | exact names such as `HyDE` |
| `number` | 8 | finding a figure |
| `table` | 8 | facts held in tables |
| `not_in_document` | 6 | whether the app refuses |

Each entry has `document`, `type`, `question`, `expected_pages` and `expected_answer`.

## Decisions

| Decision | Chosen | Rejected, and why |
|---|---|---|
| What counts as a hit | A chunk from an expected page | Chunk ids: they change every time a PDF is ingested again |
| Several pages | Any one of them counts | One page only: the same fact often appears twice |
| Unanswerable questions | Part of the set | Leaving them out: an app that never refuses would look perfect |
| Scoring answers | Refusal and cited page, checked by code | An LLM as judge: costs more calls and needs checking itself |

## Changes Made

### `scripts/benchmarking/eval_metrics.py`

| Function | Job |
|---|---|
| `first_hit_rank` | Rank of the first result on an expected page, or `None` |
| `reciprocal_rank` | `1 / rank` within the cutoff, else 0 |
| `is_refusal` | Did the answer start with the fixed refusal? |
| `cited_pages` | The pages behind the `[n]` citations |
| `answer_verdict` | One label per answer |

### `scripts/benchmarking/__init__.py`

Empty; marks the folder as a package.

## Concepts Introduced

**Hit@k.** The share of questions where a right page is in the top k. Hit@5 is what the LLM gets; Hit@20 shows what a reranker could still rescue.

**MRR (mean reciprocal rank).** The average of `1 / rank` of the first hit. First place scores 1, second 0.5, missing 0.

**Ground truth.** The known right answers that results are measured against.

## Framework Comparison

This is a test fixture plus assertion helpers, like a JUnit data set or a PHPUnit data provider, except it gives a score instead of pass or fail.

## Testing Checklist

No automated tests yet. The metric functions need no database or model, so they are easy to cover.

## Interview Questions

**1. Why Hit@5 and MRR together?**
Hit@5 says whether the right page was found; MRR says how high it was.

**2. What can this scoring not tell you?**
Whether the answer's wording is correct. Citing the right page does not prove that.

## Key Lesson

> Decide how to score before looking at results.
