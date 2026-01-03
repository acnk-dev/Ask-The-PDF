"""Turn cleaned pages into chunks, each tagged with its page and section.

Rules:
    - a heading or a new page always starts a new chunk
    - paragraphs and tables are packed together, up to max_chars
    - a paragraph or table longer than max_chars is split first (see splitting.py)
    - a new chunk starts with the last sentences of the previous one (overlap),
      unless a heading came between them or either side is a table
    - the overlap does not count towards max_chars
"""

from app.chunking.models import Chunk, Piece
from app.chunking.pieces import split_into_pieces
from app.chunking.splitting import last_sentences, split_to_fit
from app.pdf.models import Page

PART_SEPARATOR = "\n\n"  # between the paragraphs and tables inside one chunk
# Only the closest headings go in the section path. A stray top-level heading
# early in a PDF would otherwise stay at the front of every path after it.
MAX_SECTION_DEPTH = 2


def make_chunks(pages: list[Page], max_chars: int, overlap_sentences: int) -> list[Chunk]:
    chunks: list[Chunk] = []
    headings: list[Piece] = []  # the headings above the current position, outermost first
    overlap = ""  # sentences from the last chunk, waiting to start the next one
    previous_was_heading = False  # no text since the last heading

    for page in pages:
        parts: list[str] = []  # the chunk being built: its paragraphs and tables
        lead_in = ""  # the overlap the chunk being built started with
        last_part_is_table = False

        for piece in split_into_pieces(page.text):
            if piece.kind == "heading":
                save_chunk(chunks, page.number, headings, lead_in, parts)
                parts = []
                lead_in = ""
                overlap = ""  # a new section starts fresh: no overlap across a heading
                headings = add_heading(headings, piece, previous_was_heading)
                previous_was_heading = True
                continue

            previous_was_heading = False

            is_table = piece.kind == "table"
            for text in split_to_fit(piece, max_chars):
                # Adding this text would make the chunk too long: close it first.
                if parts and len(PART_SEPARATOR.join(parts + [text])) > max_chars:
                    overlap = overlap_from(parts, last_part_is_table, overlap_sentences)
                    save_chunk(chunks, page.number, headings, lead_in, parts)
                    parts = []
                    lead_in = ""

                # A new chunk starts with the overlap, unless it starts with a table.
                if not parts and not is_table:
                    lead_in = overlap
                parts.append(text)
                last_part_is_table = is_table

        # The end of a page closes the chunk; its overlap may carry onto the next page.
        if parts:
            overlap = overlap_from(parts, last_part_is_table, overlap_sentences)
        save_chunk(chunks, page.number, headings, lead_in, parts)

    return chunks


def save_chunk(
    chunks: list[Chunk],
    page_number: int,
    headings: list[Piece],
    lead_in: str,
    parts: list[str],
) -> None:
    """Add the chunk being built to `chunks`, if it has any content."""
    if not parts:
        return

    content = PART_SEPARATOR.join(parts)
    text = lead_in + PART_SEPARATOR + content if lead_in else content
    chunks.append(
        Chunk(
            index=len(chunks),
            page_number=page_number,
            section=section_path(headings),
            text=text,
        )
    )


def add_heading(headings: list[Piece], heading: Piece, previous_was_heading: bool) -> list[Piece]:
    """The new section path: headings at the same level or deeper are replaced.

    ["# III. RETRIEVAL", "## A. Retrieval Source"] + "## B. Indexing Optimization"
        -> ["# III. RETRIEVAL", "## B. Indexing Optimization"]

    Two same-level headings in a row, with no text between, are one title:
    "## Article 17" + "## Right to erasure" -> "## Article 17: Right to erasure"
    """
    if previous_was_heading and headings and headings[-1].level == heading.level:
        merged_text = f"{headings[-1].text}: {heading.text}"
        merged = Piece(kind="heading", text=merged_text, level=heading.level)
        return headings[:-1] + [merged]

    kept = []
    for existing in headings:
        if existing.level < heading.level:
            kept.append(existing)
    kept.append(heading)
    return kept


def section_path(headings: list[Piece]) -> str:
    closest = headings[-MAX_SECTION_DEPTH:]
    return " > ".join(heading.text for heading in closest)


def overlap_from(parts: list[str], last_part_is_table: bool, overlap_sentences: int) -> str:
    """The sentences to carry into the next chunk; none after a table."""
    if last_part_is_table:
        return ""
    return last_sentences(parts[-1], overlap_sentences)