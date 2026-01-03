# Commit 6: Add chunking with section paths and sentence overlap

**Commit Hash:** `d4df28d`
**Date:** 2026-01-03 10:15 IST
**Commit Message:** feat: add chunking with section paths and sentence overlap
**Phase:** 1 — Ingest (chunking)

## Overview

This commit adds `app/chunking/`, which turns the cleaned pages from `read_pdf()` into chunks. Each chunk carries its page number (for citations) and its section path (for context).

Two write-ups go with it, so this doc stays short on detail:

- [The Chunking Pipeline, Explained With Examples](chunking-pipeline.md): how the code works, line by line
- [Chunking Decisions](../articles/chunking-decisions.md): why each number and rule exists

Embedding and storing are still to come.

## Problem / Motivation

A whole page is too coarse to search, and BGE-large silently cuts off anything past 512 tokens. The old project cut text every 500 characters, often mid-word, and the line that saved a chunk was commented out.

## The Flow

```mermaid
flowchart TD
    A[Pages from read_pdf] --> B[pieces.py: headings, tables, paragraphs]
    B --> C{Heading?}
    C -- yes --> D[Close chunk, update section path]
    C -- no --> E[splitting.py: split if over the limit]
    E --> F[chunker.py: pack into chunks]
    F --> G[Add overlap when a new chunk starts]
    G --> H[List of Chunk]
```

## Decisions

| Choice | Alternative | Why the alternative was rejected |
|---|---|---|
| About 1,000 characters | 500 | In the RAG survey only 57% of paragraphs fit in 500; 95% fit in 1,000 |
| Pack whole paragraphs together | A chunk per paragraph | Many tiny chunks that don't say what they are about |
| Headings and pages always split | Let chunks cross them | Each chunk needs one page to cite and one section |
| Overlap of whole sentences | Fixed number of characters | It usually starts mid-word |
| No overlap across headings or tables | Always overlap | A sentence from another section or glued to a table row adds noise |
| Section path of the closest 2 headings | All headings | One stray top-level heading would prefix every later chunk |
| Repeat the header row in split tables | Split rows only | Rows without column names can't be read |

## Changes Made

| File | Change |
|---|---|
| `app/chunking/models.py` | `Piece` and `Chunk`; `text_for_embedding` puts the section in front of the text |
| `app/chunking/pieces.py` | Splits page text on blank lines into headings, tables and paragraphs |
| `app/chunking/splitting.py` | Splits long paragraphs and tables; picks the overlap sentences |
| `app/chunking/chunker.py` | `make_chunks()`, section paths and packing |
| `app/config.py` | New settings `chunk_max_chars` and `chunk_overlap_sentences` |
| `app/pdf/cleaning.py` | Also removes `<mark>` tags |
| `scripts/run_chunker.py` | Saves every chunk to `data/test-outputs/` for checking by eye |
| `docs/articles/`, `docs/dev-docs/` | The two write-ups; article dates corrected |

### New settings

```python
chunk_max_chars: int = 1000          # size of a chunk, without the overlap
chunk_overlap_sentences: int = 1     # sentences repeated from the previous chunk
```

Both have defaults, so `.env` needs no change. Set `CHUNK_MAX_CHARS` or `CHUNK_OVERLAP_SENTENCES` to override them. `.env.example` was not updated in this commit.

### `app/pdf/cleaning.py`

```python
# before
UNDERLINE = re.compile(r"</?u>")
# after
STYLE_TAGS = re.compile(r"</?(u|mark)>")
```

## Concepts Introduced

**Chunking.** Cutting a document into pieces small enough to embed and to put in a prompt, while each piece still makes sense.

**Overlap.** Repeating the end of one chunk at the start of the next, so "It focuses on…" keeps the name it refers to.

**Section path.** The headings above a chunk, embedded along with its text.

**Lookbehind in regex.** `(?<=[.!?])\s+` splits at the space after a sentence ends, keeping the punctuation.

## Framework Comparison

| Idea | This project | Spring AI | LangChain (Python or JS) |
|---|---|---|---|
| Splitter | our `make_chunks` | `TokenTextSplitter` | `RecursiveCharacterTextSplitter` |
| Headings as context | section path | document metadata | header-aware splitters |
| Settings | pydantic-settings | `application.properties` | constructor arguments |

Writing it by hand is deliberate: the rules are the thing to learn.

## Testing Checklist

```bash
source .venv/bin/activate
python -m scripts.run_chunker data/test1.pdf
```

Expected: a line with the page and chunk counts, then the saved file's path. In the file, check that no chunk starts mid-word, the section matches the page, and split tables repeat their header.

Results on the local test PDFs:

| PDF | Pages | Chunks | Average chunk (chars) | Longest embedded text (chars) |
|---|---|---|---|---|
| `test1.pdf` | 17 | 111 | 754 | 1,429 |
| `test2.pdf` | 88 | 507 | 862 | 1,595 |
| `test3.pdf` | 87 | 272 | 476 | 1,115 |
| `test4.pdf` | 145 | 821 | 731 | 1,504 |

Lengths are in characters. Token counts were not measured, so staying under 512 tokens is an estimate until the embedding step checks it.

No automated tests yet. `pack`, `split_table`, `add_heading` and `make_chunks` take plain data and are easy to test.

## Interview Questions

**1. What happens if a chunk is longer than the embedding model's limit?**
The end is cut off silently and never embedded, so it can't be found.

**2. Why keep page boundaries as chunk boundaries?**
So every chunk maps to exactly one page number to cite. The cost is some short chunks.

**3. Overlap and section path: what is the difference?**
Overlap repairs context lost at a chunk boundary. The section path repairs context lost deep inside a long section.

## Key Lesson

> Make every chunking number a setting with a reason behind it, so evaluation can later confirm or overturn it.
