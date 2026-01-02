"""Remove the reference list at the end of a paper.

Reference entries are full of words that match questions (paper titles) but
answer nothing, so they would crowd real explanations out of search results.

Only entries are removed, never everything after the heading: on a two-column
page the parser can place real text, such as a Conclusion, after "References".
"""

import re

from app.pdf.cleaning import strip_markup
from app.pdf.models import Page, ParseReport

REFERENCES_HEADING = re.compile(
    r"^#{1,6}\s*(references|bibliography)\s*$",
    re.IGNORECASE | re.MULTILINE,
)
ENTRY_START = re.compile(r"^\s*(?:[-*]\s*)?\[\d+\]")  # "- [12] A. Author, ..."
YEAR = re.compile(r"\b(19|20)\d{2}\b")
BLANK_LINE = re.compile(r"\n\s*\n")
# An entry cut by a page or column break loses its "[12]". After the heading,
# a paragraph shorter than this that contains a year is the rest of such an entry.
LEFTOVER_MAX_CHARS = 300


def remove_references(pages: list[Page], report: ParseReport) -> list[Page]:
    """Keep everything before the References heading; drop entries from there on."""
    start = find_references_page(pages)
    if start is None:
        return pages

    report.references_start = pages[start].number
    heading_page = pages[start]
    heading = REFERENCES_HEADING.search(heading_page.text)
    text_above = heading_page.text[: heading.start()]
    text_below = heading_page.text[heading.end() :]

    result = pages[:start]  # pages before the heading stay as they are
    heading_page_text = text_above + "\n\n" + drop_entries(text_below)
    result.append(Page(heading_page.number, strip_markup(heading_page_text)))
    for page in pages[start + 1 :]:
        result.append(Page(page.number, strip_markup(drop_entries(page.text))))
    return result


def find_references_page(pages: list[Page]) -> int | None:
    """Index of the first page with a References heading, or None."""
    for index, page in enumerate(pages):
        if REFERENCES_HEADING.search(page.text):
            return index
    return None


def drop_entries(text: str) -> str:
    """Remove the paragraphs that are reference entries; keep all others."""
    kept = []
    for paragraph in BLANK_LINE.split(text):
        if not is_reference_entry(paragraph):
            kept.append(paragraph)
    return "\n\n".join(kept)


def is_reference_entry(paragraph: str) -> bool:
    # A whole entry starts with its number: "[12] A. Author, ...".
    if ENTRY_START.match(paragraph):
        return True
    # The end of an entry split by a page or column break: short, ends with the year.
    is_short = len(paragraph) < LEFTOVER_MAX_CHARS
    has_year = YEAR.search(paragraph) is not None
    return is_short and has_year