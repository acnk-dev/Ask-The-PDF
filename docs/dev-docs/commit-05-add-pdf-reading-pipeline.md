# Commit 5: Add PDF reading pipeline with table and column fixes

**Commit Hash:** `f007e7a`
**Date:** 2026-01-02 09:40 IST
**Commit Message:** feat: add pdf reading pipeline with table and column fixes
**Phase:** 1 — Ingest (read and clean)

## Overview

Commit 4 explored how to parse PDFs in one standalone script. This commit turns what was learned into a real package, `app/pdf/`. One function, `read_pdf(path)`, returns clean text for each page, with its page number, and a report of what was fixed or skipped.

It also adds `scripts/run_pipeline.py`, which saves that output to a file for checking by eye, and an illustrated write-up of each parsing problem: [PDF Parsing, Explained With Pictures](pdf-parsing-problems/pdf-parsing-problems.md).

Reading and cleaning are done. Chunking, embedding and storing are still to come in Phase 1.

## Problem / Motivation

The exploration script was one long file that printed to the terminal. The app needs something it can import: the chunker must receive pages as data, and each step must be small enough to read and, later, test.

## The Pipeline

```mermaid
flowchart TD
    A[layout.py: run layout model once] --> B[tables.py: replace broken tables]
    B --> C[columns.py: fix two-column order]
    C --> D[cleaning.py: remove markup]
    D --> E[page_filters.py: skip contents pages]
    E --> F[references.py: drop reference entries]
    F --> G[page_filters.py: skip empty pages]
    G --> H[Pages and ParseReport]
```

The first three steps after the layout model work page by page. The last three run over the whole list, because references start on one page and continue on later ones. Empty pages are removed last, since dropping references can leave a page empty.

## How the Modules Depend on Each Other

```mermaid
flowchart LR
    R[reader.py] --> L[layout.py]
    R --> T[tables.py]
    R --> C[columns.py]
    R --> CL[cleaning.py]
    R --> PF[page_filters.py]
    R --> RF[references.py]
    T --> CL
    RF --> CL
```

All of them share the data classes in `models.py`. None of them imports FastAPI, so they can run from scripts and tests.

## Decisions

| Choice | Alternative | Why the alternative was rejected |
|---|---|---|
| A package, `app/pdf/`, one file per step | A single `app/pdf.py` | Table, column and reference rules are unrelated; together they are hard to read |
| Data classes (`Block`, `Page`, `ParseReport`) | Plain dictionaries | A mistyped key fails late and an editor can't help |
| Data classes | Pydantic models | This data comes from our own code, not from a client, so there is nothing to validate |
| `frozen=True` on blocks and pages | Editing them in place | A step returns a new object, so an earlier step's data can't change underneath it |
| A `ParseReport` passed through the steps | Printing inside each step | The script and, later, logs can present the same facts their own way |
| `sort=True` only inside a broken table's rectangle | On the whole page | On a whole two-column page it mixes the columns. Inside one table it reads row by row, which is what we want |
| `scripts/inspect_pdf.py` left as it is | Deleting it | It still shows page previews and the `--layout-only` comparison. Its logic is now duplicated, so `app/pdf/` is the version that counts |

The reasoning behind each parsing rule, with pictures, is in the [write-up](pdf-parsing-problems/pdf-parsing-problems.md).

## Changes Made

| File | Job |
|---|---|
| `app/pdf/__init__.py` | Marks the folder as a package |
| `app/pdf/models.py` | `Block`, `LayoutPage`, `Page`, `ParseReport` |
| `app/pdf/layout.py` | Runs `pymupdf4llm` once and cuts each page into blocks |
| `app/pdf/tables.py` | Spots glued rows or made-up words and swaps in plain text |
| `app/pdf/columns.py` | Compares three reading orders on two-column pages |
| `app/pdf/cleaning.py` | Removes picture text, soft hyphens and formatting marks |
| `app/pdf/page_filters.py` | Skips contents pages and empty pages |
| `app/pdf/references.py` | Removes reference entries, keeps other text |
| `app/pdf/reader.py` | `read_pdf()`, which runs the steps in order |
| `scripts/run_pipeline.py` | Saves the report and every page's text to `data/test-outputs/` |
| `docs/dev-docs/pdf-parsing-problems/` | The write-up and its 14 images |

### `app/pdf/reader.py` — the core loop

```python
for layout_page in layout_pages:
    pdf_page = doc[layout_page.number - 1]      # PyMuPDF counts pages from 0
    blocks = fix_broken_tables(pdf_page, layout_page.blocks, report)
    blocks = fix_column_order(pdf_page, blocks, report)

    text = join_blocks(blocks) if blocks else layout_page.text
    pages.append(Page(layout_page.number, strip_markup(text)))
```

### New since the exploration script

| Addition | What it handles |
|---|---|
| Picture text removal | Text inside diagrams is read straight across the diagram and comes out as noise |
| Soft hyphen removal | Rejoins words marked as split across lines |

## Concepts Introduced

**Data classes.** `@dataclass` writes the constructor, equality and printing for you, like a Java `record`. `frozen=True` makes instances read-only. `replace(block, text=...)` copies one with a field changed.

**`field(default_factory=list)`.** Gives every `ParseReport` its own list. A plain `= []` would be shared, and data classes refuse it.

**Properties.** `@property` lets `block.width` be computed on demand but read like a field, like a getter without the parentheses.

**Enums.** `Column.LEFT`, `Column.RIGHT`, `Column.FULL` and `Column.MIDDLE` replace loose strings, so a typo is an error.

**Running a module.** `python -m scripts.run_pipeline` puts the project root on the import path, so `from app.pdf...` works.

## Framework Comparison

| Idea | Python | Spring Boot | Laravel | Node |
|---|---|---|---|---|
| Read-only data object | frozen dataclass | `record` | `readonly class` | `Object.freeze` / TypeScript `readonly` |
| Fixed set of values | `Enum` | `enum` | `enum` | TypeScript `enum` |
| Group of related classes | package folder | package | namespace | folder with modules |
| Command-line helper | `python -m scripts.x` | `CommandLineRunner` | `php artisan` | `node scripts/x.js` |

## Testing Checklist

```bash
source .venv/bin/activate
python -m scripts.run_pipeline data/test1.pdf
```

Expected: a line with the time and pages kept, then the path of the saved file.

Results on the four local test PDFs before this commit:

| PDF | Time | Pages kept | Characters | Tables found | Pages with tables replaced |
|---|---|---|---|---|---|
| `test1.pdf` | 7.2 s | 17 of 21 | 74,639 | 4 | 2 |
| `test2.pdf` | 14.9 s | 88 of 88 | 353,980 | 0 | 0 |
| `test3.pdf` | 23.6 s | 87 of 87 | 131,868 | 71 | 35 |
| `test4.pdf` | 36.1 s | 145 of 150 | 556,905 | 121 | 36 |

A run without errors does not show the text is right. Open the saved file and compare some pages with the PDF, especially pages listed under "Tables replaced".

There are no automated tests yet. Good first ones: `strip_markup`, `has_glued_rows`, `left_then_right` and `drop_entries`, which take plain data and need no PDF.

## Interview Questions

**1. Why keep the page number with the text from the very first step?**
Answers cite pages. If page boundaries are lost during parsing, they can't be recovered after chunking.

**2. Why remove reference entries instead of cutting the document at "References"?**
On two-column pages the parser can place real text after the heading, and appendices often follow the references. Cutting would silently lose them.

**3. How would you test a parsing pipeline?**
Unit tests for the pure functions, and a few real PDFs whose expected text has been checked by eye, to catch regressions.

## Key Lesson

> Keep parsing separate from the web app. A function that takes a path and returns data can be run, inspected and tested on its own.
