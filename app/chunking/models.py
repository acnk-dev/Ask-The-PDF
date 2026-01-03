"""The data passed between the steps of chunking."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Piece:
    """One part of a page: a heading, a table, or a paragraph."""

    kind: str  # "heading", "table" or "paragraph"
    text: str  # for headings, the text without the #s
    level: int = 0  # heading level: 1 for #, 2 for ##, ...; 0 for anything else


@dataclass(frozen=True)
class Chunk:
    """A piece of a document small enough to embed and to put in a prompt."""

    index: int  # position in the whole document, from 0
    page_number: int  # the page this chunk's text comes from
    section: str  # headings above it, e.g. "III. RETRIEVAL > D. Embedding"; "" before the first
    text: str  # overlap from the previous chunk + this chunk's content

    @property
    def text_for_embedding(self) -> str:
        """The section path in front of the text, so the vector knows the topic."""
        if not self.section:
            return self.text
        return f"{self.section}\n\n{self.text}"