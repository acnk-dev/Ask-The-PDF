# Commit 4: Add PDF inspection script for layout-agnostic parsing

**Commit Hash:** `e31811a`
**Date:** 2025-12-30 21:40 IST
**Commit Message:** feat: add pdf inspection script for layout-agnostic parsing
**Phase:** 1 — Ingest (exploration of the PDF reading step)

## Overview

Before building the real ingest pipeline, this commit adds `scripts/inspect_pdf.py`: a standalone tool that parses a PDF page by page and shows what the text looks like after cleaning. It was used to test one parsing approach against many PDF layouts, and the findings are written into the script's docstring. It also adds the PDF libraries it needs, and two articles of notes on RAG and vector search.

The script is a development tool. It imports nothing from `app/`, and the app does not use it yet.

## Problem / Motivation

The old project (DocuChat) read PDFs with plain PyMuPDF text, and the results were poor. Everything after this step (chunking, embeddings, search, answers) is only as good as the text it receives, so reading PDFs correctly had to come first.

The rule in `CLAUDE.md` is one general path for every PDF, with no rules written for a particular book or paper. So the question was: can one pipeline cope with two columns, tables, running headers, scanned pages and slides?

## Decisions

### How to read the PDF

| Option | Result | Verdict |
|---|---|---|
| PyMuPDF `page.get_text()` | Reads characters in storage order. Headings look like normal text, tables become one value per line | Rejected: this was the DocuChat approach |
| Same, with `sort=True` | Sorts top to bottom, so the left and right columns are mixed line by line | Rejected: it scrambles two-column pages |
| `pymupdf4llm` `table_strategy` setting | Output identical, character for character | Rejected: the layout package ignores it |
| `pymupdf4llm` in layout mode alone | Good almost everywhere, but broke on one long table without vertical lines | Kept as the base, with fixes on top |
| Re-parse the whole page in legacy mode when a table looks broken | Fixed the table, but the rest of the page got worse (no `##` headings, hard-wrapped lines), and a healthy multi-line table was read column by column | Rejected |

### What was settled on: fix broken tables, not broken pages

```mermaid
flowchart TD
    A[Parse each page once in layout mode] --> B{Table on the page?}
    B -- no --> E[Check reading order]
    B -- yes --> C{Table looks broken?}
    C -- no --> E
    C -- yes --> D[Replace only that table with plain text from its region]
    D --> E
    E --> F[Clean text]
    F --> G[Skip contents pages, drop reference entries]
```

Layout mode reports every region it found: class, rectangle and character range in the Markdown. That is enough to replace one table and leave the rest of the page alone.

### How to decide a table is broken

The check looks at the output, not at the PDF, so it stays PDF-agnostic. Either sign is enough:

| Sign | Rule | Measured |
|---|---|---|
| Word fragments | Words in the table that appear nowhere in the plain text of the same region ("Dttb", "Meth" + "od") | 1% or more. The broken tables scored 11% and 2%. Every healthy table scored exactly 0% |
| Merged rows | A row where **every** cell contains `<br>` | 30% or more of body rows. The broken table had 18 of 34 (53%) |

"Every cell" matters: the first version flagged any row with `<br>`, which also flagged a healthy table whose cells really hold several lines (4 of 12 rows in a generated test).

### Reading order on two-column pages

Layout mode can split a page into horizontal bands, so a paragraph lands under the wrong heading. The script compares three opinions:

| Opinion | Where it comes from |
|---|---|
| layout | the order layout mode produced |
| geometry | left column top to bottom, then right, with full-width blocks splitting the page |
| storage | the order the PDF stores its text in |

If layout and geometry agree, nothing changes. On a clean two-column page geometry wins. Otherwise two of three must agree, or the page is reported "uncertain" and left as layout mode had it. On the RAG survey, pages 9, 10 and 16 were reordered and checked by eye against the PDF.

### Other choices

| Choice | Alternative rejected | Reason |
|---|---|---|
| Remove only reference entries after the "References" heading | Cut the page at the heading and stop | On a two-column page the parser can place the Conclusion after that heading; the first version silently dropped it |
| Detect headings after cleaning | Detect in raw text | The raw text is `## **References**`, which a pattern for `## References` misses |
| Skip pages with a "Contents" heading | Keep them | Dotted leaders come out as a table and add only noise |
| Report scanned pages as empty | OCR | Out of scope for now (`use_ocr=False`) |
| A standalone script | Putting it straight into `app/` | The rules need testing on real PDFs first, and it stays runnable on its own |

## Changes Made

### `scripts/inspect_pdf.py`

| Part | Job |
|---|---|
| `clean_text` | Removes `<sup>`, `<u>`, bold and italic markers, blockquote markers; turns `<br>` into a space; trims trailing spaces; collapses blank lines |
| `page_blocks` | Splits a layout-mode page into its blocks, using each block's character range |
| `has_merged_rows`, `has_word_fragments`, `table_looks_broken` | The two "broken table" signs |
| `fix_broken_tables` | Replaces a broken table with plain text read from its own region |
| `column_of`, `geometric_order`, `stream_positions`, `fix_reading_order` | The reading-order comparison |
| `is_citation`, `drop_citations` | Removes reference entries, including ones cut by a page break |
| `main` | Parses with `pymupdf4llm.to_markdown(doc, page_chunks=True, header=False, footer=False, use_ocr=False)`, then prints a summary and page previews |

Usage:

```bash
python scripts/inspect_pdf.py data/paper.pdf              # every page, previews
python scripts/inspect_pdf.py data/paper.pdf 1 6 17       # only these pages
python scripts/inspect_pdf.py data/paper.pdf 6 --full     # whole page text
python scripts/inspect_pdf.py data/paper.pdf 6 --layout-only   # skip the fixes, to compare
```

### `requirements.txt`

| Package | Why it is there |
|---|---|
| `pymupdf` | The PDF library: opens files, reads text and page geometry |
| `pymupdf4llm` | Converts pages to Markdown, with headings and tables |
| `pymupdf_layout` | The layout model that finds headings, tables and columns. With it installed, `pymupdf4llm` 2.x uses it and ignores the older `table_strategy` setting |
| `onnxruntime` | Runs the layout model on the CPU |
| `numpy` | Array library needed by `onnxruntime` and `pymupdf` |
| `networkx` | Graph library, needed by `pymupdf` |
| `tabulate` | Prints tables as text, needed by `pymupdf` |
| `psutil` | Process information, needed by `pymupdf` |
| `flatbuffers`, `protobuf`, `packaging` | Needed by `onnxruntime` |

### `docs/articles/`

Two notes written while learning: `why-rag-exists.md` and `vector-search-and-faiss.md`. They are reading material and nothing in the app depends on them.

## Concepts Introduced

**Layout analysis.** A PDF stores positioned characters, not paragraphs or tables. A layout model looks at where text sits on the page and guesses which parts are headings, body text, tables and figures.

**ONNX.** A file format for trained models. `onnxruntime` runs them on the CPU without PyTorch.

**Page chunks.** `page_chunks=True` returns one dictionary per page, with its text and metadata including the page number. Page numbers are needed later for citations.

**Context manager.** `with pymupdf.open(path) as doc:` closes the file even if parsing fails halfway.

## Framework Comparison

| Idea | This project | Spring Boot | Laravel | Node |
|---|---|---|---|---|
| PDF text | PyMuPDF, pymupdf4llm | Apache PDFBox, Tika | `spatie/pdf-to-text`, `smalot/pdfparser` | `pdf-parse`, `pdfjs-dist` |
| Runner for a standalone helper | `python scripts/x.py` | a `CommandLineRunner` bean | `php artisan` command | `node scripts/x.js` |

## Testing Checklist

```bash
source .venv/bin/activate
python scripts/inspect_pdf.py data/test1.pdf
python scripts/inspect_pdf.py data/test1.pdf 1 --full
python scripts/inspect_pdf.py data/test1.pdf --layout-only
```

Expected: a summary line (pages in the PDF, pages kept), then page previews. The summary reports tables found, pages where a table was replaced, and pages where reading order was fixed or uncertain.

Findings recorded in the script's docstring, from the RAG survey (21 pages, two columns, three large tables) and generated PDFs:

- Tables I and II were repaired; Tables III and IV were left alone.
- Reading order was fixed on pages 9, 10 and 16.
- A three-column newsletter was left as layout had it ("uncertain", and layout was right).
- One-column reports, textbooks, Word documents and slides were never reordered.

Known limits, also from the docstring: scanned pages come out empty, a replaced table loses its Markdown structure, hyphenated words are already joined by the parser, and author-year references are not recognised as citations.

There are no automated tests yet. The script's behaviour will need them when it moves into `app/`.

## Interview Questions

**1. Why not just use PyMuPDF's plain text for a RAG pipeline?**
It ignores layout. Headings, columns and tables lose their structure, so chunks mix unrelated text and retrieval gets worse.

**2. How can you detect that a parser got a table wrong without a reference answer?**
Compare its output with an independent reading of the same region. Words the parser produced that exist nowhere in the plain text are fragments, and healthy tables score zero.

**3. Why fix only the broken table and not the whole page?**
Re-parsing the page also changed the parts that were right: headings were lost and lines hard-wrapped. A narrow fix can't break what already works.

## Key Lesson

> Measure the failure before writing the fix. A rule like "any row with `<br>`" looked reasonable and still flagged a healthy table. Testing the rule on known-good tables found the real signal.
