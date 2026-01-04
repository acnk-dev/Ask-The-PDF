# Commit 8: Add token limit splitting for oversized chunks

**Commit Hash:** `c05713a`
**Date:** 2026-01-04 12:05 IST
**Commit Message:** fix: add token limit splitting for oversized chunks
**Phase:** 1 — Ingest (chunking fix)

## Overview

This commit stops long chunks from being cut off. It adds `fit_to_token_limit()`, which splits any chunk too long for the embedding model, and `embed_chunks()`, which applies it before embedding. It also adds a script that checks chunk lengths against the limit, and the ingest script.

## Problem / Motivation

| | |
|---|---|
| **Symptom** | 13 of 1,711 chunks across four test PDFs were over 512 tokens, the longest 774 |
| **Expected** | Every part of every chunk is embedded |
| **Actual** | The model drops everything after token 512, with at most a warning, so that text can't be found by vector search |
| **Cause** | The chunker counts characters; the model counts tokens |

Prose is about 4 characters per token. Tables full of pipes, dots and numbers can be under 2, so a 1,000-character chunk can be far more than 250 tokens.

## Decisions

| Option | Verdict |
|---|---|
| Lower `chunk_max_chars` for every chunk | Rejected: shortens all prose to suit a few dense tables, and still guarantees nothing |
| Let the model truncate | Rejected: text is lost silently |
| Count tokens inside the chunker | Not chosen: the chunker would depend on the model's tokenizer |
| A separate step after chunking | **Chosen:** the chunker stays simple, and the step works however a chunk came to be long |

## How It Works

```mermaid
flowchart TD
    A[Chunk] --> B{Over the token limit?}
    B -- no --> C[Keep as it is]
    B -- yes --> D[Turn the limit into a character budget]
    D --> E[Split by rows or sentences]
    E --> F{Only one part?}
    F -- yes --> G[Cut near the middle]
    F -- no --> B
    G --> B
    C --> H[Renumber all chunks]
```

## Changes Made

### `app/embeddings/embeddings.py`

```python
def embed_chunks(chunks):
    model = loaded_model()
    fitted = fit_to_token_limit(chunks, model.tokenizer, model.max_seq_length)
    vectors = embed_passages([chunk.text_for_embedding for chunk in fitted])
    return fitted, vectors
```

It returns the chunks as well as the vectors, because splitting changes the list: the caller must store the fitted chunks, not the originals. The limit comes from the model (`max_seq_length`, 512 for BGE-large), so it follows a change of model.

### `app/embeddings/token_limit.py`

```python
chars_per_token = len(chunk.text_for_embedding) / tokens     # this chunk's own density
budget = int(max_tokens * chars_per_token * SAFETY_MARGIN) - len(chunk.section) - 2
```

| Part | Job |
|---|---|
| `fit_to_token_limit` | Splits long chunks and numbers all chunks again |
| `split_to_fit_tokens` | Splits one chunk, and repeats on any part still too long |
| `count_tokens` | Counts what the model would read, including its 2 special tokens |
| `split_in_half` | Last resort for one very long line or sentence |

- The count includes the section path, because that is embedded too.
- `SAFETY_MARGIN = 0.9` aims a little under, since a part can be denser than the whole.
- Markdown tables repeat their header in each part, using `split_table` from the chunker.
- Parts keep their page number and section, so citations still work. Split parts get no overlap.

### `scripts/check_tokens.py`

For each PDF, prints the chunks over the limit before fitting and how many remain after.

### `scripts/run_ingest.py`

Parses, chunks, embeds and stores one PDF. `--replace` deletes the stored copy first. It hashes the file, so the same PDF is not stored twice. It runs in one database transaction, so a failed run leaves the earlier copy in place. The transaction stays open while the PDF is parsed and embedded, which is fine for a script but not for a web request.

## Concepts Introduced

**Tokenizer.** It cuts text into the units the model reads. Each model has its own, so the count must come from the model's tokenizer.

**Truncation.** Models have a fixed input length and drop what doesn't fit.

**Recursion.** `split_to_fit_tokens` calls itself on each part until every part fits.

**Passing the tokenizer in.** `fit_to_token_limit(chunks, tokenizer, max_tokens)` doesn't load a model itself, so it can be tested with a fake tokenizer.

## Framework Comparison

| Idea | This project | Spring AI | LangChain |
|---|---|---|---|
| Size by tokens | a second pass with the model's tokenizer | `TokenTextSplitter` | `from_huggingface_tokenizer` |
| Command-line job | `python -m scripts.run_ingest` | `CommandLineRunner` | a Python or Node script |

## Testing Checklist

```bash
source .venv/bin/activate
python -m scripts.check_tokens data/test1.pdf data/test2.pdf data/test3.pdf data/test4.pdf
```

Results before this commit:

| PDF | Chunks | Over 512 tokens | After fitting | Still over |
|---|---|---|---|---|
| `test1.pdf` | 111 | 1 | 112 | 0 |
| `test2.pdf` | 507 | 0 | 507 | 0 |
| `test3.pdf` | 272 | 5 | 277 | 0 |
| `test4.pdf` | 821 | 7 | 828 | 0 |

To ingest a PDF:

```bash
python -m scripts.run_ingest data/test1.pdf --replace
```

For `test1.pdf`, parsing through storing was also run on the CPU in a rolled-back transaction: 112 chunks, 112 vectors, 112 rows.

No automated tests yet; `fit_to_token_limit` is a good first one.

## Interview Questions

**1. Why can't a character limit guarantee a token limit?**
The number of characters per token depends on the text. Numbers and symbols split into many more tokens than common words.

**2. Why split after chunking instead of lowering the chunk size?**
Only a few dense chunks are affected. Lowering the size would hurt all the others.

**3. What stops the recursive split from looping forever?**
Each split makes strictly shorter parts, and if rows or sentences can't divide a chunk, it is cut in half.

## Key Lesson

> Check the limit with the same tool that enforces it.
