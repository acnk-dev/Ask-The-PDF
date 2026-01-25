# Commit 13: Drop citations that are not retrieved excerpts

**Date:** 2026-01-25 11:45 IST
**Commit Message:** fix: drop citations that are not retrieved excerpts
**Phase:** 2 — Basic RAG

## Overview

Answers sometimes cited numbers that came from the PDF's own text, not from the chunks sent to the model. The prompt now warns against this, and any citation outside the excerpt numbers is removed.

## Problem / Motivation

| | |
|---|---|
| **Symptom** | Citations such as `[15][16]` when only 5 excerpts were sent |
| **Expected** | Every citation points to one of the excerpts |
| **Actual** | The model copied the document's numbering, such as GDPR recitals `(15)` and `(16)`, as citations |

## Decisions

| Decision | Chosen | Rejected, and why |
|---|---|---|
| Where to fix | Prompt and code together | Prompt only: a model can still ignore it |
| Invalid citation | Remove it | Keep it: it points to nothing. Ask again: another paid call |
| Where the code lives | `app/rag/citations.py` | Inside `answer.py`: this has no Groq dependency and is easy to test |

## Changes Made

### `app/rag/citations.py` (new)

`clean_citations` turns the model's own `【2†L1-L4】` style into `[2]`, then removes numbers outside `1..source_count`.

```
"...national security [2][15][16]."  ->  "...national security [2]."
```

### `app/rag/answer.py`

- A new rule in the system prompt: numbers inside the excerpt text are the document's own.
- The prompt header states the range: `Excerpts (cite them as [1] to [5]):`.
- Uses `clean_citations`.

## Concepts Introduced

**Output validation.** Treat a model's reply like user input: check it in code before passing it on.

## Framework Comparison

Like validating a request in Spring Boot or Laravel, except it is the model's output being checked.

## Known Limitations

- A wrong citation that happens to be between 1 and 5 is not detected.
- The tidy-up also removes the space before words that start with a dot or colon, so `the .env file` becomes `the.env file`.

## Testing Checklist

Ask a GDPR question that touches the recitals, and check every number in the answer appears in `sources`. `clean_citations` needs no model or database, so it is a good first unit test.

## Interview Questions

**1. Why not rely on the prompt?**
Instructions lower the chance of a mistake; code guarantees the result.

**2. Does this make citations correct?**
No. It guarantees they exist, not that the excerpt supports the claim.

## Key Lesson

> A valid citation is not the same as a correct one, but an invalid one is easy to stop.
