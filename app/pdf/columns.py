"""Check and fix the reading order of two-column pages.

The layout model is usually right, but when both columns have a gap at the
same height it can read the page across in bands: top-left, top-right,
bottom-left, bottom-right. A paragraph then lands under the wrong heading.

Three opinions on the order:
    layout model    the order the layout model produced
    left then right down the left column, then the right; a block across
                    the page (title, wide table) starts a new section
    file order      the order the PDF file stores its text in

    layout model agrees with left-then-right    -> keep it
    clear two-column page                       -> use left-then-right
    file order agrees with left-then-right      -> use left-then-right
    otherwise                                   -> keep the layout model's, "uncertain"
"""

from enum import Enum

import pymupdf

from app.pdf.models import BBox, Block, ParseReport

# Blocks shorter than this are left out when comparing orders: a heading or
# a caption sitting a few points off its neighbour says nothing about order.
MIN_PARAGRAPH_CHARS = 40
# How far (in PDF points) a block must reach past the middle of the page,
# on both sides, to count as crossing it.
CROSSING_MARGIN = 20
# A block crossing the middle must be at least this share of the page width
# to be full-width. A narrower one (a centre column, a sidebar) means the
# page is not a clear two-column layout.
FULL_WIDTH_RATIO = 0.6
# Slack, in points, when matching the file's text boxes to the blocks.
MATCH_MARGIN = 2


class Column(Enum):
    LEFT = "left"
    RIGHT = "right"
    FULL = "full"  # a wide block across both columns
    MIDDLE = "middle"  # a narrow block across the middle: not a clear two-column page


def fix_column_order(pdf_page: pymupdf.Page, blocks: list[Block], report: ParseReport) -> list[Block]:
    """Return the page's blocks in the right reading order."""
    page_number = pdf_page.number + 1  # PyMuPDF counts pages from 0
    page_width = pdf_page.rect.width

    paragraphs = paragraphs_only(blocks)
    sides = [column_of(block, page_width) for block in paragraphs]
    if sides.count(Column.LEFT) < 2 or sides.count(Column.RIGHT) < 2:
        return blocks  # not a two-column page

    reordered = left_then_right(blocks, page_width)
    if paragraphs_only(reordered) == paragraphs:
        return blocks  # the layout model already got it right

    # Every paragraph is clearly in one column or across the whole page:
    # the positions leave no doubt, so left-then-right wins on its own.
    if Column.MIDDLE not in sides:
        report.order_fixed_on.append(page_number)
        return reordered

    # Not clear-cut: use left-then-right only if the file's order agrees.
    if file_order_agrees(pdf_page, reordered):
        report.order_fixed_on.append(page_number)
        return reordered

    report.order_uncertain_on.append(page_number)
    return blocks


def paragraphs_only(blocks: list[Block]) -> list[Block]:
    """The blocks long enough to judge reading order by."""
    paragraphs = []
    for block in blocks:
        if len(block.text.strip()) >= MIN_PARAGRAPH_CHARS:
            paragraphs.append(block)
    return paragraphs


def column_of(block: Block, page_width: float) -> Column:
    middle = page_width / 2
    reaches_into_left = block.left < middle - CROSSING_MARGIN
    reaches_into_right = block.right > middle + CROSSING_MARGIN

    if reaches_into_left and reaches_into_right:
        if block.width >= FULL_WIDTH_RATIO * page_width:
            return Column.FULL
        return Column.MIDDLE

    centre = (block.left + block.right) / 2
    if centre < middle:
        return Column.LEFT
    return Column.RIGHT


def left_then_right(blocks: list[Block], page_width: float) -> list[Block]:
    """Read the left column, then the right. A block across the page starts a new section."""
    result: list[Block] = []
    left: list[Block] = []
    right: list[Block] = []

    for block in sorted(blocks, key=top_edge):
        side = column_of(block, page_width)
        if side == Column.LEFT:
            left.append(block)
        elif side == Column.RIGHT:
            right.append(block)
        else:
            # A block across the page: finish the section above it first.
            result += sorted(left, key=top_edge) + sorted(right, key=top_edge)
            left = []
            right = []
            result.append(block)

    result += sorted(left, key=top_edge) + sorted(right, key=top_edge)
    return result


def top_edge(block: Block) -> float:
    return block.top


def file_order_agrees(pdf_page: pymupdf.Page, ordered: list[Block]) -> bool:
    """True if the file stores the paragraphs' text in the same order as `ordered`."""
    file_boxes = stored_text_boxes(pdf_page)

    positions = []
    for paragraph in paragraphs_only(ordered):
        position = position_in_file(paragraph, file_boxes)
        if position is not None:
            positions.append(position)

    return positions == sorted(positions)


def stored_text_boxes(pdf_page: pymupdf.Page) -> list[BBox]:
    """The rectangles of the page's text, in the order the file stores them."""
    boxes = []
    for stored_block in pdf_page.get_text("blocks"):
        boxes.append(tuple(stored_block[:4]))  # the rest is text and ids
    return boxes


def position_in_file(block: Block, file_boxes: list[BBox]) -> int | None:
    """Position of the first stored text box whose centre lies inside the block."""
    for position, box in enumerate(file_boxes):
        centre_x = (box[0] + box[2]) / 2
        centre_y = (box[1] + box[3]) / 2
        left, top, right, bottom = block.bbox
        inside_x = left - MATCH_MARGIN <= centre_x <= right + MATCH_MARGIN
        inside_y = top - MATCH_MARGIN <= centre_y <= bottom + MATCH_MARGIN
        if inside_x and inside_y:
            return position
    return None