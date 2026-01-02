"""Find tables the layout model broke, and replace them with plain text.

A broken table is replaced by the plain text inside its rectangle on the page.
The Markdown columns are lost, but every word is spelled right.
"""

import re
from dataclasses import replace

import pymupdf

from app.pdf.cleaning import strip_markup
from app.pdf.models import Block, ParseReport

# A row is "glued" when every cell has <br>: two rows stacked into one.
# A table is broken when at least this share of its body rows are glued
# (Table I in the RAG survey: 28 of 57 rows, 49%; healthy tables: 0%).
GLUED_ROW_RATIO = 0.3
# Tables with fewer rows than this are too small to judge by glued rows.
MIN_TABLE_ROWS = 5
# A table is broken when at least this share of its words appear nowhere in
# the plain text of its rectangle (Table I: 11%, Table II: 2%, healthy: 0%).
MADE_UP_WORD_RATIO = 0.01

WORD = re.compile(r"[A-Za-z0-9]+")
RUN_OF_SPACES = re.compile(r" {2,}")


def fix_broken_tables(pdf_page: pymupdf.Page, blocks: list[Block], report: ParseReport) -> list[Block]:
    """Replace every broken table on the page with its plain text."""
    fixed = []
    replaced_any = False

    for block in blocks:
        if not block.is_table:
            fixed.append(block)
            continue

        report.tables_found += 1
        plain_text = plain_text_in(pdf_page, block)
        if table_is_broken(block.text, plain_text):
            fixed.append(replace(block, text=tidy_spacing(plain_text)))
            replaced_any = True
        else:
            fixed.append(block)

    if replaced_any:
        report.tables_replaced_on.append(pdf_page.number + 1)  # PyMuPDF counts pages from 0
    return fixed


def plain_text_in(pdf_page: pymupdf.Page, block: Block) -> str:
    """The page's plain text inside the block's rectangle.

    Read top to bottom (sort=True): inside one table, that means row by row.
    """
    return pdf_page.get_text("text", clip=pymupdf.Rect(block.bbox), sort=True)


def table_is_broken(table_markdown: str, plain_text: str) -> bool:
    """Either sign is enough: glued rows, or words that are not on the page."""
    return has_glued_rows(table_markdown) or has_made_up_words(table_markdown, plain_text)


def has_glued_rows(table_markdown: str) -> bool:
    """True when many body rows have <br> in every cell.

    A healthy cell with several lines ("Retrieval Quality<br>Generation Quality")
    sits next to cells without <br>, so its row does not count.
    """
    rows = []
    for line in table_markdown.splitlines():
        if is_table_row(line):
            rows.append(line)
    if len(rows) < MIN_TABLE_ROWS:
        return False

    body_rows = rows[1:]  # the header row often has <br> for good reasons
    glued = 0
    for row in body_rows:
        if row_is_glued(row):
            glued += 1
    return glued / len(body_rows) >= GLUED_ROW_RATIO


def is_table_row(line: str) -> bool:
    """A Markdown table row, but not the |---|---| line under the header."""
    is_separator = set(line) <= set("|-: ")
    return line.startswith("|") and not is_separator


def row_is_glued(row: str) -> bool:
    cells = []
    for cell in row.strip().strip("|").split("|"):
        if cell.strip():
            cells.append(cell)
    return len(cells) >= 2 and all("<br>" in cell for cell in cells)


def has_made_up_words(table_markdown: str, plain_text: str) -> bool:
    """True when the table has words that appear nowhere in the plain text.

    Pieces like "Meth" + "od" or "Inerence" mean the layout model cut words
    apart; the plain text of the same rectangle has the real words.
    """
    table_words = WORD.findall(strip_markup(table_markdown))
    if not table_words:
        return False

    real_words = set(WORD.findall(plain_text))
    made_up = 0
    for word in table_words:
        if word not in real_words:
            made_up += 1
    return made_up / len(table_words) >= MADE_UP_WORD_RATIO


def tidy_spacing(plain_text: str) -> str:
    """Plain text pads cells with long runs of spaces; shrink each run to two."""
    lines = []
    for line in plain_text.strip().splitlines():
        lines.append(RUN_OF_SPACES.sub("  ", line.strip()))
    return "\n".join(lines)