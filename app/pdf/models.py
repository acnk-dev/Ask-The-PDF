"""The data passed between the steps of reading a PDF."""

from dataclasses import dataclass, field

BBox = tuple[float, float, float, float]  # left, top, right, bottom, in PDF points


@dataclass(frozen=True)
class Block:
    """One region the layout model found on a page: a paragraph, heading, table..."""

    kind: str  # layout class, e.g. "text", "section-header", "table"
    bbox: BBox
    text: str  # this region's Markdown

    @property
    def is_table(self) -> bool:
        return self.kind == "table"

    # PDF coordinates start at the top-left corner, so a smaller top is higher on the page.
    @property
    def left(self) -> float:
        return self.bbox[0]

    @property
    def top(self) -> float:
        return self.bbox[1]

    @property
    def right(self) -> float:
        return self.bbox[2]

    @property
    def width(self) -> float:
        return self.right - self.left


@dataclass(frozen=True)
class LayoutPage:
    """One page as the layout model returned it, before any fixes."""

    number: int  # 1-based page number
    text: str  # the page's full Markdown, used if no blocks were found
    blocks: list[Block]  # in the layout model's reading order


@dataclass(frozen=True)
class Page:
    """A finished page: cleaned text, ready for chunking."""

    number: int  # 1-based, as used in citations
    text: str


@dataclass
class ParseReport:
    """What happened while reading a PDF, for logs and the inspect script."""

    total_pages: int = 0
    tables_found: int = 0
    tables_replaced_on: list[int] = field(default_factory=list)
    order_fixed_on: list[int] = field(default_factory=list)
    order_uncertain_on: list[int] = field(default_factory=list)
    contents_pages: list[int] = field(default_factory=list)
    empty_pages: list[int] = field(default_factory=list)
    references_start: int | None = None