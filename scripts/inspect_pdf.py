"""Inspect how a PDF parses, page by page. A standalone exploration script.

This is a development tool, not part of the app. It does not import anything
from `app/`. Use it to look at a new PDF before trusting the pipeline with it:
which pages parse cleanly, which tables break, what the cleaned text looks like.

Usage (from the project root, with the venv active):
    python scripts/inspect_pdf.py data/paper.pdf              # every page, previews
    python scripts/inspect_pdf.py data/paper.pdf 1 6 17       # only these pages
    python scripts/inspect_pdf.py data/paper.pdf 6 --full     # whole page text
    python scripts/inspect_pdf.py data/paper.pdf 6 --layout-only
                                    # skip the table and reading-order fixes, to compare
Long output is easier to read in an editor:
    python scripts/inspect_pdf.py data/paper.pdf --full > data/inspect.md

Findings
========
First tested on "Retrieval-Augmented Generation for Large Language Models:
A Survey" (21 pages, two columns, three large tables), then on generated
PDFs covering other common layouts (see "Layouts tested" below).

What did not work
-----------------
1. PyMuPDF plain text (`page.get_text()`), the original DocuChat approach.
   Reads characters in the order the PDF stores them and ignores layout:
   headings look like normal text, tables become one value per line.
   With `sort=True` it sorts top-to-bottom, which mixes the left and right
   columns of a two-column page line by line.

2. pymupdf4llm's `table_strategy` ("lines", "lines_strict", "text").
   No effect at all: the output was identical, character for character.
   With the layout package installed (pymupdf4llm 2.x), tables are found by
   the layout model and this older setting is ignored.

3. Layout mode alone.
   Good almost everywhere, but broke on Table I (page 6): a long, tightly
   spaced table with no vertical lines. The layout model guessed the rows
   wrong. It merged neighbouring rows ("DenseX [30]<br>EAR [31]") and split
   single lines of letters across two rows ("Dttb" + "aase-ase" = "Dataset-base",
   "If" + "nerence" = "Inference"). The PDF itself is fine (checked against a
   screenshot); the table reconstruction is what fails.

4. Re-parsing the whole page in legacy mode when a table looked broken.
   Fixed Table I's words, but:
   - the rest of the page was re-parsed too, and got worse: headings were no
     longer marked as `##` and every line was hard-wrapped (page 15)
   - the first "broken" rule (30% of rows contain <br>) also flagged Table IV,
     a healthy table whose cells really do hold several lines; legacy mode
     then read it column by column and lost which framework had which metric.
     A generated table with multi-line cells confirmed it: 4 of 12 rows (33%)
     contained <br>, so the old rule called a healthy table broken
   - `use_layout()` is a program-wide switch, which would need a lock once
     uploads run in the background

What we settled on: fix broken tables, not broken pages
-------------------------------------------------------
    parse every page once, in layout mode
    for each table the layout model found on the page:
        if that table looks broken:
            replace only that table's text with PyMuPDF plain text,
            read from the table's own region of the page

Layout mode reports every region it found in `page_boxes`: its class
(text, section-header, table, ...), its rectangle on the page, and the
character range it covers in the Markdown. That is enough to swap out one
table and leave everything else on the page untouched.

"Looks broken" checks the output, not the PDF, so it stays PDF-agnostic.
Two signs, either is enough:

1. Word fragments. Every word in the table must also appear in the plain
   text read from the same region of the page. Words that do not ("Dttb",
   "Inerence", "Meth" + "od", "ummarzaton") mean the parser cut words apart.
   Table I: 11% of words were fragments. Table II: 2%. Every healthy table
   tested (Tables III and IV, and all generated tables): exactly 0%.
   Threshold: 1%. This one caught Table II, which the rule below missed:
   its rows were jumbled and citations split ("[3], [ [20]", "4], [22]"),
   but no row was merged with <br>.

2. Merged rows. A row counts as merged only when EVERY cell contains <br>:
    merged rows:      |DenseX [30]<br>EAR [31]|FactoW<br>Dataset-base|Text<br>Text|
    multi-line cells: |RGB|Retrieval Quality<br>Generation Quality|Accuracy|
A table is broken when at least 30% of its body rows are merged.
On Table I, 18 of 34 body rows (53%) were merged. On the healthy
multi-line tables (Table IV, and a generated copy of it), 0 rows were.

Reading order on two-column pages
---------------------------------
Plain PyMuPDF text reads text in the order the PDF stores it. LaTeX and Word
store the left column first, so that order is usually right, but other PDF
makers can store text in drawing order. Layout mode works the order out from
where blocks sit on the page instead, which is right most of the time, but it
can split a page into horizontal bands when both columns have empty space at
the same height: top of left column, top of right column, bottom of left,
bottom of right. A paragraph then lands under the wrong heading, and a
sentence that wraps from the left column to the right comes out back to front.

The fix compares three opinions on each two-column page:
    layout   the order layout mode produced
    geometry left column top to bottom, then right column, with full-width
             blocks (title, wide table or figure) splitting the page
    storage  the order the PDF stores the text in (plain PyMuPDF blocks)

    layout agrees with geometry   -> nothing to do
    clean two-column page         -> reorder by geometry
    storage agrees with geometry  -> reorder by geometry (two of three agree)
    otherwise                     -> keep layout's order, report "uncertain"

A page is "clean two-column" when every text block sits in one column or
spans most of the page width. A narrow block crossing the middle (the centre
column of a three-column page, a sidebar) makes the geometry unreliable, so
then it needs the storage order to agree before anything moves.
Only blocks with 40+ characters are compared; short ones are too noisy.

On the RAG survey, pages 9, 10 and 16 were reordered, and all three were
checked against the PDF: each fix was correct (for example, page 9 had the
right column's "2) Fine-tuning Embedding Model" before the left column's
"D. Embedding" section).

Results on generated PDFs: the banded LaTeX paper was fixed on all 3 pages;
a two-column PDF that stores its right column first, where both layout and
storage order were wrong, was fixed by geometry; a three-column newsletter
was left alone ("uncertain", and layout had it right); one-column reports,
textbooks, Word documents and slides were never touched.

Cleaning (applied to every page)
--------------------------------
- <sup>…</sup> removed (author and footnote markers: "Gao<sup>a</sup>")
- <u> underline tags removed ("<u>Medical</u>", "<u>Table 3: ...</u>")
- <br> inside table cells turned into a space
- **bold** and _italic_ markers removed (snake_case words left alone)
- "> " blockquote markers removed (author affiliations, footnotes)
- trailing spaces trimmed, 3+ newlines collapsed to one blank line

Headings are detected AFTER cleaning: the raw text has "## **References**",
and a pattern for "## References" misses it. This was a real bug: the first
version never found the references heading on generated LaTeX papers.

References
----------
From the "References" / "Bibliography" heading onward, reference-list
entries ("- [12] A. Author, ...") are removed, and everything else is kept.
An entry split by a page or column break continues without its "[12]"
("planner for personalized knowledge-grounded dialogue, arXiv ..., 2023."),
so a paragraph under 300 characters that contains a year is removed too.
Text above the heading on the same page is never filtered.
The first version cut the page at the heading and stopped reading. On a
two-column page the parser can place another section after the References
heading (see "reading order" below), and that version silently dropped the
paper's whole Conclusion. Removing only the entries avoids that, and also
keeps any appendix that comes after the references.

Contents pages
--------------
A page with a "Contents" / "Table of Contents" heading is skipped. Its dotted
lines ("Indexes . . . . . 3") came out as a table and would only add noise.

Layouts tested
==============
Besides the RAG survey, generated PDFs (LaTeX, LibreOffice, beamer) with
numbered sentences, so reading order could be checked automatically:

| Layout                                   | Result                                    |
|------------------------------------------|-------------------------------------------|
| Two-column paper, full-width tables,     | headings, lists, captions, tables OK;     |
| figure, equation, footnotes, references  | banded reading order fixed on all pages   |
| Two-column, right column stored first    | reading order fixed by geometry           |
| Three-column newsletter                  | left as layout had it (correct)           |
| One-column report, ruled grid table,     | order, headings, table all OK; running    |
| running header/footer, footnote, figure  | header and "Page n" footer removed        |
| Textbook (book class): contents page,    | order and headings OK; contents page      |
| chapters, sections, code block           | skipped; code kept; blank page skipped    |
| Word-style document (LibreOffice)        | everything OK                             |
| Slides (beamer)                          | titles and bullets OK; a table without    |
|                                          | lines became one line of text; a slide    |
|                                          | with only an image came out empty         |
| Scanned pages (images only)              | no text, reported as empty pages          |

Known limitations
=================
- Reading order is only checked on two-column pages. Pages reported as
  "uncertain" (three columns, sidebars, mixed layouts with conflicting
  evidence) keep layout mode's order, which may be wrong.
- Reordering moves short blocks by geometry too: a second author name in the
  right column ("Vik Mehta") ends up after the left column's text.
- A replaced table loses its Markdown structure; rows become plain lines with
  cells separated by two spaces. Correct words matter more than structure.
- Words hyphenated across lines are already joined by the parser
  ("domain-specific" -> "domainspecific") and cannot be recovered.
- A large decorative first letter (drop cap) can jumble the first sentence.
- Reference entries in author-year style ("Lewis, P. (2020). ...") are not
  recognised as citations and stay in the text.
- Scanned pages have no text layer and come out empty; OCR is out of scope.
"""

import re
import sys

import pymupdf
import pymupdf4llm

PREVIEW_CHARS = 3000
BROKEN_TABLE_RATIO = 0.3  # share of table body rows that are merged
FRAGMENT_RATIO = 0.01  # share of table words that do not exist anywhere in the table's region
MIN_TABLE_ROWS = 5  # smaller tables are too small to judge
MIN_BLOCK_CHARS = 40  # shorter blocks are ignored when comparing reading orders
SPAN_MARGIN = 20  # points a block must reach past the page middle to span both columns
FULL_WIDTH_RATIO = 0.6  # a block crossing the middle must be this wide to count as full-width

SUP = re.compile(r"<sup>.*?</sup>")
BR = re.compile(r"<br\s*/?>")
BOLD = re.compile(r"\*\*(.+?)\*\*")
ITALIC = re.compile(r"(?<!\w)_(.+?)_(?!\w)")
QUOTE = re.compile(r"^>\s?", re.MULTILINE)
TRAILING_SPACES = re.compile(r"[ \t]+$", re.MULTILINE)
EXTRA_BLANK_LINES = re.compile(r"\n{3,}")
UNDERLINE = re.compile(r"</?u>")
WORD = re.compile(r"[A-Za-z0-9]+")
WIDE_GAP = re.compile(r" {2,}")
REFERENCES = re.compile(
    r"^#{1,6}\s*(references|bibliography)\s*$\n?",
    re.IGNORECASE | re.MULTILINE,
)
CONTENTS = re.compile(
    r"^#{1,6}\s*(table of contents|contents)\s*$",
    re.IGNORECASE | re.MULTILINE,
)
# A reference-list entry: "- [12] A. Author, ..." or "[12] A. Author, ..."
CITATION = re.compile(r"^\s*(?:[-*]\s*)?\[\d+\]")
PARAGRAPH_BREAK = re.compile(r"\n\s*\n")
YEAR = re.compile(r"\b(19|20)\d{2}\b")
CONTINUATION_MAX_CHARS = 300  # a short paragraph with a year, after the references heading


def clean_text(text: str) -> str:
    # <sup> goes first: `development**<sup>1</sup> **.**` only pairs its **
    # markers correctly once the superscript is gone.
    text = SUP.sub("", text)
    text = UNDERLINE.sub("", text)
    text = BR.sub(" ", text)
    text = BOLD.sub(r"\1", text)
    text = ITALIC.sub(r"\1", text)
    text = QUOTE.sub("", text)
    text = TRAILING_SPACES.sub("", text)
    text = EXTRA_BLANK_LINES.sub("\n\n", text)
    return text.strip()


def row_is_merged(row: str) -> bool:
    # Merged rows split every cell; a real multi-line cell splits only some.
    cells = [cell for cell in row.strip().strip("|").split("|") if cell.strip()]
    return len(cells) >= 2 and all("<br>" in cell for cell in cells)


def has_merged_rows(table_markdown: str) -> bool:
    # Table rows start with "|"; skip the |---| separator line and the header row.
    rows = [
        line
        for line in table_markdown.splitlines()
        if line.startswith("|") and not set(line) <= set("|-: ")
    ]
    if len(rows) < MIN_TABLE_ROWS:
        return False

    body = rows[1:]
    merged = sum(1 for row in body if row_is_merged(row))
    return merged / len(body) >= BROKEN_TABLE_RATIO


def has_word_fragments(table_markdown: str, plain_text: str) -> bool:
    # Words the parser produced that appear nowhere in the plain text of the
    # same region ("Dttb", "Inerence", "Meth" + "od") mean it cut words apart.
    # Healthy tables in every test scored exactly 0%.
    words = WORD.findall(clean_text(table_markdown))
    if not words:
        return False
    known = set(WORD.findall(plain_text))
    fragments = sum(1 for word in words if word not in known)
    return fragments / len(words) >= FRAGMENT_RATIO


def table_looks_broken(table_markdown: str, plain_text: str) -> bool:
    return has_merged_rows(table_markdown) or has_word_fragments(table_markdown, plain_text)


def page_blocks(raw: dict) -> list[dict]:
    """Split a layout-mode page into its blocks, in layout mode's reading order.

    Each block's `pos` is its character range in the page Markdown. Together
    the blocks cover the whole page text, so joining them rebuilds the page.
    """
    boxes = sorted(
        (box for box in raw.get("page_boxes", []) if box.get("pos")),
        key=lambda box: box["pos"][0],
    )
    text = raw["text"]
    return [
        {"class": box["class"], "bbox": box["bbox"], "text": text[box["pos"][0] : box["pos"][1]]}
        for box in boxes
    ]


def fix_broken_tables(blocks: list[dict], page: pymupdf.Page) -> tuple[int, int]:
    """Replace each broken table block with plain text read from its page region.

    Returns the number of tables found and the number replaced.
    """
    found = replaced = 0
    for block in blocks:
        if block["class"] != "table":
            continue
        found += 1
        plain = page.get_text("text", clip=pymupdf.Rect(block["bbox"]), sort=True).strip()
        if table_looks_broken(block["text"], plain):
            # Plain text pads cells with spaces to line them up; keep a
            # two-space gap between cells and drop the rest.
            lines = (WIDE_GAP.sub("  ", line.strip()) for line in plain.splitlines())
            block["text"] = "\n".join(lines) + "\n\n"
            replaced += 1
    return found, replaced


def column_of(bbox: tuple, page_width: float) -> str:
    """Which column a block belongs to: "left", "right", "full" or "middle".

    A wide block crossing the middle (title, wide table or figure) spans both
    columns. A narrow block crossing the middle does not fit a two-column page
    at all (the centre column of a three-column page, a sidebar).
    """
    middle = page_width / 2
    x0, _, x1, _ = bbox
    if x0 < middle - SPAN_MARGIN and x1 > middle + SPAN_MARGIN:
        return "full" if x1 - x0 >= FULL_WIDTH_RATIO * page_width else "middle"
    return "left" if (x0 + x1) / 2 < middle else "right"


def geometric_order(blocks: list[dict], page_width: float) -> list[int]:
    """Two-column reading order worked out from block positions alone.

    Full-width blocks split the page into sections. Inside each section, read
    the whole left column top to bottom, then the whole right column.
    """
    by_top = sorted(range(len(blocks)), key=lambda i: blocks[i]["bbox"][1])
    order, left, right = [], [], []

    def flush() -> None:
        order.extend(sorted(left, key=lambda i: blocks[i]["bbox"][1]))
        order.extend(sorted(right, key=lambda i: blocks[i]["bbox"][1]))
        left.clear()
        right.clear()

    for i in by_top:
        column = column_of(blocks[i]["bbox"], page_width)
        if column in ("full", "middle"):
            flush()
            order.append(i)
        elif column == "left":
            left.append(i)
        else:
            right.append(i)
    flush()
    return order


def stream_positions(blocks: list[dict], page: pymupdf.Page) -> dict[int, int]:
    """Where each layout block's text sits in the PDF's own storage order.

    Plain PyMuPDF blocks come out in the order the PDF stores them. A layout
    block gets the position of the first plain block whose centre is inside it.
    """
    plain_blocks = page.get_text("blocks")
    positions = {}
    for i, block in enumerate(blocks):
        area = pymupdf.Rect(block["bbox"]) + (-2, -2, 2, 2)
        for position, plain in enumerate(plain_blocks):
            centre = pymupdf.Point((plain[0] + plain[2]) / 2, (plain[1] + plain[3]) / 2)
            if centre in area:
                positions[i] = position
                break
    return positions


def fix_reading_order(blocks: list[dict], page: pymupdf.Page) -> tuple[list[dict], str]:
    """Check a two-column page's order and fix it when the evidence is clear.

    Three opinions on the order: layout mode, geometry (left column then right,
    split at full-width blocks), and the PDF's storage order. Only blocks with
    real text are compared; short ones (an author name) are too noisy.

    - layout agrees with geometry          -> "ok", nothing to do
    - clean two-column page                -> trust geometry, "fixed"
    - otherwise, storage order agrees      -> two of three agree, "fixed"
    - otherwise                            -> "uncertain", keep layout's order
    A page with fewer than two text blocks per column returns "single-column".
    """
    width = page.rect.width
    meaningful = {i for i, block in enumerate(blocks) if len(block["text"].strip()) >= MIN_BLOCK_CHARS}
    sides = [column_of(blocks[i]["bbox"], width) for i in meaningful]
    if sides.count("left") < 2 or sides.count("right") < 2:
        return blocks, "single-column"

    layout = [i for i in range(len(blocks)) if i in meaningful]
    geometry_full = geometric_order(blocks, width)
    geometry = [i for i in geometry_full if i in meaningful]
    if layout == geometry:
        return blocks, "ok"

    # Every text block sits clearly in one column or spans the full width:
    # the geometry is unambiguous, so it wins on its own.
    if "middle" not in sides:
        return [blocks[i] for i in geometry_full], "fixed"

    positions = stream_positions(blocks, page)
    known = [i for i in geometry if i in positions]
    if sorted(known, key=lambda i: positions[i]) == known:
        return [blocks[i] for i in geometry_full], "fixed"
    return blocks, "uncertain"


def is_citation(paragraph: str) -> bool:
    # An entry starts with "[12]". An entry cut by a page or column break
    # continues without it ("planner for personalized ... arXiv, 2023."), so a
    # short paragraph containing a year counts too.
    if CITATION.match(paragraph):
        return True
    return len(paragraph) < CONTINUATION_MAX_CHARS and bool(YEAR.search(paragraph))


def drop_citations(text: str) -> str:
    # Remove reference-list entries but keep any other paragraph, such as a
    # section the parser placed after the References heading, or an appendix.
    paragraphs = PARAGRAPH_BREAK.split(text)
    return "\n\n".join(p for p in paragraphs if not is_citation(p))


def main() -> None:
    full = "--full" in sys.argv
    layout_only = "--layout-only" in sys.argv
    args = [arg for arg in sys.argv[1:] if arg not in ("--full", "--layout-only")]
    if not args:
        print("Usage: python scripts/inspect_pdf.py <pdf path> [page numbers...] [--full] [--layout-only]")
        sys.exit(1)

    path = args[0]
    wanted = {int(n) for n in args[1:]}

    # A context manager closes the file even if parsing fails halfway.
    with pymupdf.open(path) as doc:
        raw_pages = pymupdf4llm.to_markdown(
            doc,
            page_chunks=True,
            header=False,
            footer=False,
            use_ocr=False,
        )

        kept = 0
        in_references = False
        references_page = None
        contents_pages = []
        empty_pages = []
        tables_found = 0
        fixed_tables = []
        order_fixed = []
        order_uncertain = []
        output = []

        for raw in raw_pages:
            number = raw["metadata"]["page_number"]
            page = doc[number - 1]
            notes = []

            blocks = page_blocks(raw)
            if blocks and not layout_only:
                found, replaced = fix_broken_tables(blocks, page)
                tables_found += found
                if replaced:
                    fixed_tables.append(number)
                    notes.append(f"{replaced} table(s) replaced")

                blocks, order = fix_reading_order(blocks, page)
                if order == "fixed":
                    order_fixed.append(number)
                    notes.append("reading order fixed")
                elif order == "uncertain":
                    order_uncertain.append(number)
                    notes.append("reading order uncertain")

            # Blocks can be reordered, so never rely on each one ending with a
            # newline: strip them and put a blank line between every two.
            # clean_text() collapses any extra blank lines afterwards.
            text = "\n\n".join(block["text"].strip() for block in blocks) if blocks else raw["text"]

            # Detect headings after cleaning: the raw text has "## **References**".
            cleaned = clean_text(text)

            if CONTENTS.search(cleaned):
                contents_pages.append(number)
                continue

            heading = None if in_references else REFERENCES.search(cleaned)
            if heading:
                # Only the text after the heading is filtered; the text above it
                # on the same page (the end of the conclusion) is kept as it is.
                in_references = True
                references_page = number
                before, after = cleaned[: heading.start()], cleaned[heading.end() :]
                cleaned = clean_text(before + "\n\n" + drop_citations(after))
            elif in_references:
                cleaned = clean_text(drop_citations(cleaned))

            if not cleaned:
                empty_pages.append(number)
            else:
                kept += 1
                if not wanted or number in wanted:
                    shown = cleaned if full else cleaned[:PREVIEW_CHARS]
                    note = "".join(f" | {n}" for n in notes)
                    header = f"{'=' * 25} page {number} | {len(cleaned)} chars{note} {'=' * 25}"
                    output.append(f"{header}\n{shown}\n")

    print(f"{len(raw_pages)} pages in the PDF, {kept} kept with text")
    if references_page:
        print(f"References start on page {references_page}; citation entries removed from there on")
    if contents_pages:
        print(f"Contents pages skipped: {contents_pages}")
    if empty_pages:
        print(f"Pages with no text (images or scans?): {empty_pages}")
    if layout_only:
        print("Table and reading-order fixes skipped (--layout-only)\n")
    else:
        print(f"Tables found: {tables_found}, broken tables replaced on pages: {fixed_tables or 'none'}")
        print(f"Reading order fixed on pages: {order_fixed or 'none'}")
        print(f"Reading order uncertain (left as layout mode had it) on pages: {order_uncertain or 'none'}\n")
    print("\n".join(output))


if __name__ == "__main__":
    main()