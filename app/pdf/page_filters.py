"""Drop whole pages that have nothing worth searching."""

import re

from app.pdf.models import Page, ParseReport

CONTENTS_HEADING = re.compile(
    r"^#{1,6}\s*(table of contents|contents)\s*$",
    re.IGNORECASE | re.MULTILINE,
)


def skip_contents_pages(pages: list[Page], report: ParseReport) -> list[Page]:
    """Drop "Contents" pages: chapter names and dotted lines only add noise."""
    kept = []
    for page in pages:
        if CONTENTS_HEADING.search(page.text):
            report.contents_pages.append(page.number)
        else:
            kept.append(page)
    return kept


def skip_empty_pages(pages: list[Page], report: ParseReport) -> list[Page]:
    """Drop pages with no text: pictures only, blank, scanned, or only references."""
    kept = []
    for page in pages:
        if page.text:
            kept.append(page)
        else:
            report.empty_pages.append(page.number)
    return kept