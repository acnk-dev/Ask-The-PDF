"""Split a page's text into headings, tables and paragraphs."""

import re

from app.chunking.models import Piece

BLANK_LINE = re.compile(r"\n\s*\n")
HEADING = re.compile(r"^(#{1,6})\s+(.+)$")  # "## A. Naive RAG" -> level 2, "A. Naive RAG"


def split_into_pieces(page_text: str) -> list[Piece]:
    """One piece per block of text between blank lines.

    The PDF pipeline puts every heading, paragraph and table in its own block,
    so blank lines are where pieces begin and end.
    """
    pieces = []
    for block in BLANK_LINE.split(page_text):
        block = block.strip()
        if not block:
            continue

        heading = HEADING.match(block)
        if heading and "\n" not in block:
            level = len(heading.group(1))
            pieces.append(Piece(kind="heading", text=heading.group(2).strip(), level=level))
        elif is_table(block):
            pieces.append(Piece(kind="table", text=block))
        else:
            pieces.append(Piece(kind="paragraph", text=block))
    return pieces


def is_table(block: str) -> bool:
    """A block with line breaks is table-like.

    The PDF pipeline joins each paragraph into a single line, so line breaks
    inside a block mean rows: a Markdown table (lines starting with "|"), a
    broken table that was replaced with plain text, or a code block.
    """
    return "\n" in block