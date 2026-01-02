"""Read a PDF into clean, page-numbered text: the entry point of app/pdf.

Each step lives in its own file:

    layout.py        run the layout model, split pages into blocks
    tables.py        replace broken tables with plain text
    columns.py       fix the reading order of two-column pages
    cleaning.py      remove formatting marks
    page_filters.py  drop contents pages and empty pages
    references.py    remove the reference list
"""

import pymupdf

from app.pdf.cleaning import strip_markup
from app.pdf.columns import fix_column_order
from app.pdf.layout import join_blocks, run_layout_model
from app.pdf.models import Page, ParseReport
from app.pdf.page_filters import skip_contents_pages, skip_empty_pages
from app.pdf.references import remove_references
from app.pdf.tables import fix_broken_tables


def read_pdf(path: str) -> tuple[list[Page], ParseReport]:
    """Read a PDF into cleaned pages, plus a report of what was fixed or skipped."""
    report = ParseReport()
    pages = []

    # The context manager closes the file even if reading fails halfway.
    with pymupdf.open(path) as doc:
        layout_pages = run_layout_model(doc)
        report.total_pages = len(layout_pages)

        for layout_page in layout_pages:
            pdf_page = doc[layout_page.number - 1]  # PyMuPDF counts pages from 0
            blocks = fix_broken_tables(pdf_page, layout_page.blocks, report)
            blocks = fix_column_order(pdf_page, blocks, report)

            # A page with no blocks (rare) falls back to the layout model's full text.
            text = join_blocks(blocks) if blocks else layout_page.text
            pages.append(Page(layout_page.number, strip_markup(text)))

    pages = skip_contents_pages(pages, report)
    pages = remove_references(pages, report)
    pages = skip_empty_pages(pages, report)
    return pages, report