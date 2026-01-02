"""Run the layout model and split each page into blocks."""

import pymupdf
import pymupdf4llm

from app.pdf.models import Block, LayoutPage


def run_layout_model(doc: pymupdf.Document) -> list[LayoutPage]:
    """Run layout mode once for the whole document, and return its pages."""
    raw_pages = pymupdf4llm.to_markdown(
        doc,
        page_chunks=True,  # one result per page, so page numbers survive
        header=False,  # drop running headers
        footer=False,  # drop page numbers and footers
        use_ocr=False,  # scanned PDFs are out of scope
    )

    pages = []
    for raw_page in raw_pages:
        pages.append(
            LayoutPage(
                number=raw_page["metadata"]["page_number"],
                text=raw_page["text"],
                blocks=blocks_from_layout(raw_page),
            )
        )
    return pages


def blocks_from_layout(raw_page: dict) -> list[Block]:
    """Cut a page's Markdown into one block per region the layout model found.

    Each region ("page box") has a kind, a rectangle and "pos": the start and
    end of its text within the page's Markdown.
    """
    page_text = raw_page["text"]
    regions = [box for box in raw_page.get("page_boxes", []) if box.get("pos")]
    regions.sort(key=lambda box: box["pos"][0])  # the layout model's reading order

    blocks = []
    for region in regions:
        start, end = region["pos"]
        block = Block(kind=region["class"], bbox=tuple(region["bbox"]), text=page_text[start:end])
        blocks.append(block)
    return blocks


def join_blocks(blocks: list[Block]) -> str:
    """One text for the page, with a blank line between blocks.

    Blocks can be reordered, so never rely on each one ending with a newline.
    """
    return "\n\n".join(block.text.strip() for block in blocks)