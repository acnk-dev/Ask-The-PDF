# PDF Parsing, Explained With Pictures

**Date:** 2 January 2026

What goes wrong when a PDF becomes text, shown on real pages, with the exact code that handles each problem. Each section has four parts:

1. **The picture**: a real page with the problem highlighted.
2. **What's going on**: the problem in plain English.
3. **How we deal with it**: the idea behind the fix.
4. **In the code**: which file, which function, which lines, and what each line does.

Line numbers match the simplified files in `app/pdf/`: `models.py`, `layout.py`, `cleaning.py`, `tables.py`, `columns.py`, `page_filters.py`, `references.py` and `reader.py`.

Most pages need no fixing. On the 21-page survey, 15 pages go straight through. This guide is about the exceptions.

## How to read the pictures

- **Blue** boxes: the left column. **Orange**: the right column. **Grey**: anything across the middle.
- **Numbered circles**: the order the text is read in.
- **Red**: a problem, or text we remove. **Green**: text we keep.
- A legend under each picture names what the coloured boxes mean.

---

## Step 0: How a page becomes blocks

![The blocks the layout model found on page 2](images/parsing/00-blocks.png)

### What's going on

Before anything else, the layout model looks at each page and draws boxes around its parts: paragraphs, headings, captions, pictures, tables. Each box is a **block**: a kind (like "text" or "section-header"), a rectangle on the page, and the block's text. Every later step works on these blocks.

The page number at the top right becomes an empty block, because we asked for headers and footers to be removed. The picture has no text at all.

### In the code

The layout model runs once for the whole PDF, in `layout.py`, `run_layout_model`:

```python
# layout.py, lines 9–28
 9  def run_layout_model(doc: pymupdf.Document) -> list[LayoutPage]:
10      """Run layout mode once for the whole document, and return its pages."""
11      raw_pages = pymupdf4llm.to_markdown(
12          doc,
13          page_chunks=True,  # one result per page, so page numbers survive
14          header=False,  # drop running headers
15          footer=False,  # drop page numbers and footers
16          use_ocr=False,  # scanned PDFs are out of scope
17      )
18  
19      pages = []
20      for raw_page in raw_pages:
21          pages.append(
22              LayoutPage(
23                  number=raw_page["metadata"]["page_number"],
24                  text=raw_page["text"],
25                  blocks=blocks_from_layout(raw_page),
26              )
27          )
28      return pages
```

- **Line 11:** run pymupdf4llm on the whole document.
- **Line 13:** give back one result per page, so we always know which page text came from (needed for citations later).
- **Lines 14–15:** drop the running header and the page number.
- **Line 16:** don't try to read text out of images (scanned pages are out of scope).
- **Lines 19–28:** turn each page's result into a `LayoutPage`: its number, its full text, and its blocks.

pymupdf4llm gives each page's full text, plus a list of regions with the character range (`pos`) each one covers in that text. `blocks_from_layout` cuts the text into blocks:

```python
# layout.py, lines 37–46
37      page_text = raw_page["text"]
38      regions = [box for box in raw_page.get("page_boxes", []) if box.get("pos")]
39      regions.sort(key=lambda box: box["pos"][0])  # the layout model's reading order
40  
41      blocks = []
42      for region in regions:
43          start, end = region["pos"]
44          block = Block(kind=region["class"], bbox=tuple(region["bbox"]), text=page_text[start:end])
45          blocks.append(block)
46      return blocks
```

- **Line 38:** keep the regions that have text (a picture has none).
- **Line 39:** put them in the order their text starts. That's the layout model's reading order.
- **Lines 42–45:** one `Block` per region: its kind, its rectangle, and its slice of the page text (`page_text[start:end]`).

Then `read_pdf` in `reader.py` sends every page through the fixes, in this order:

```python
# reader.py, lines 30–46
30      with pymupdf.open(path) as doc:
31          layout_pages = run_layout_model(doc)
32          report.total_pages = len(layout_pages)
33  
34          for layout_page in layout_pages:
35              pdf_page = doc[layout_page.number - 1]  # PyMuPDF counts pages from 0
36              blocks = fix_broken_tables(pdf_page, layout_page.blocks, report)
37              blocks = fix_column_order(pdf_page, blocks, report)
38  
39              # A page with no blocks (rare) falls back to the layout model's full text.
40              text = join_blocks(blocks) if blocks else layout_page.text
41              pages.append(Page(layout_page.number, strip_markup(text)))
42  
43      pages = skip_contents_pages(pages, report)
44      pages = remove_references(pages, report)
45      pages = skip_empty_pages(pages, report)
46      return pages, report
```

- **Line 31:** the layout model, once (above).
- **Line 35:** the PyMuPDF page, which the table and column fixes read from directly.
- **Line 36:** fix broken tables (Part 1).
- **Line 37:** fix two-column reading order (Part 2).
- **Lines 40–41:** join the blocks into one text, remove formatting (Part 5), and keep it as a `Page`.
- **Line 43:** drop contents pages (Part 4).
- **Line 44:** remove the reference list (Part 3).
- **Line 45:** drop pages with nothing left (Part 4).

---

## Part 1: Tables

The parser writes tables as Markdown (`|cell|cell|`). Usually that's right. Sometimes it gets a table badly wrong.

### Problem 1: Two rows glued into one

![Merged rows in Table I](images/parsing/01-merged-rows.png)

#### What's going on

In the PDF, "DenseX" and "EAR" are two rows. The parser glued them into one row, and dropped letters on the way:

```
|DenseX [30]<br>EAR [31]|FactoW<br>Dataset-base|Text<br>Text|Proposton<br>Sentence|Inerence<br>Tuning|
```

"FactoidWiki" became "FactoW", "Proposition" became "Proposton", "Inference" became "Inerence". A search for "FactoidWiki" would never find this table. 28 of the table's 57 rows look like this.

#### How we deal with it

**Spot it:** in a glued row, **every** cell has a `<br>`, because every cell holds two rows' worth of text. If at least 30% of the rows are like that, the table is broken.

**Fix it:** throw away the parser's table and use the plain text from the same area of the page. It loses the `|` columns but has every word right:

```
DenseX [30]  FactoidWiki  Text  Proposition  Inference  Once
EAR [31]  Dataset-base  Text  Sentence  Tuning  Once
```

#### In the code

`reader.py`, line 36: hands the page and its blocks to the table fix:

```python
# reader.py, line 36
36              blocks = fix_broken_tables(pdf_page, layout_page.blocks, report)
```

`tables.py`, `fix_broken_tables`: goes through the blocks and replaces broken tables:

```python
# tables.py, lines 31–49
31      fixed = []
32      replaced_any = False
33  
34      for block in blocks:
35          if not block.is_table:
36              fixed.append(block)
37              continue
38  
39          report.tables_found += 1
40          plain_text = plain_text_in(pdf_page, block)
41          if table_is_broken(block.text, plain_text):
42              fixed.append(replace(block, text=tidy_spacing(plain_text)))
43              replaced_any = True
44          else:
45              fixed.append(block)
46  
47      if replaced_any:
48          report.tables_replaced_on.append(pdf_page.number + 1)  # PyMuPDF counts pages from 0
49      return fixed
```

- **Lines 35–37:** anything that isn't a table is kept as it is.
- **Line 39:** count the table in the report.
- **Line 40:** read the plain text inside the table's rectangle.
- **Line 41:** ask whether the parser's table is broken.
- **Line 42:** if so, make a copy of the block with the tidied plain text instead. (`replace` makes a changed copy of a frozen dataclass.)
- **Lines 44–45:** otherwise keep the parser's table.
- **Lines 47–48:** note the page in the report if anything was replaced.

`tables.py`, `plain_text_in`: the plain text inside a rectangle:

```python
# tables.py, lines 52–57
52  def plain_text_in(pdf_page: pymupdf.Page, block: Block) -> str:
53      """The page's plain text inside the block's rectangle.
54  
55      Read top to bottom (sort=True): inside one table, that means row by row.
56      """
57      return pdf_page.get_text("text", clip=pymupdf.Rect(block.bbox), sort=True)
```

- **Line 57:** `clip=` reads only inside the block's rectangle; `sort=True` reads top to bottom, which inside one table means row by row.

`tables.py`, `table_is_broken`: either check is enough:

```python
# tables.py, lines 60–62
60  def table_is_broken(table_markdown: str, plain_text: str) -> bool:
61      """Either sign is enough: glued rows, or words that are not on the page."""
62      return has_glued_rows(table_markdown) or has_made_up_words(table_markdown, plain_text)
```

`tables.py`, `has_glued_rows`: the glued-row check:

```python
# tables.py, lines 71–83
71      rows = []
72      for line in table_markdown.splitlines():
73          if is_table_row(line):
74              rows.append(line)
75      if len(rows) < MIN_TABLE_ROWS:
76          return False
77  
78      body_rows = rows[1:]  # the header row often has <br> for good reasons
79      glued = 0
80      for row in body_rows:
81          if row_is_glued(row):
82              glued += 1
83      return glued / len(body_rows) >= GLUED_ROW_RATIO
```

- **Lines 71–74:** keep only the table's rows (not the `|---|---|` line under the header).
- **Lines 75–76:** under 5 rows, a table is too small to judge this way.
- **Line 78:** skip the header row, which often has `<br>` for good reasons (`Retrieval<br>Data Type`).
- **Lines 79–82:** count the glued rows.
- **Line 83:** broken if at least 30% are glued (`GLUED_ROW_RATIO`, line 18).

`tables.py`, `is_table_row` and `row_is_glued`: one line, one row:

```python
# tables.py, lines 86–97
86  def is_table_row(line: str) -> bool:
87      """A Markdown table row, but not the |---|---| line under the header."""
88      is_separator = set(line) <= set("|-: ")
89      return line.startswith("|") and not is_separator
90  
91  
92  def row_is_glued(row: str) -> bool:
93      cells = []
94      for cell in row.strip().strip("|").split("|"):
95          if cell.strip():
96              cells.append(cell)
97      return len(cells) >= 2 and all("<br>" in cell for cell in cells)
```

- **Lines 88–89:** a row starts with `|`; the separator line is made only of `|`, `-`, `:` and spaces.
- **Lines 93–96:** split the row into its cells, ignoring empty ones.
- **Line 97:** glued if there are at least 2 cells and **every** cell has `<br>`.

`tables.py`, `tidy_spacing`: the plain text pads cells with long runs of spaces; this shrinks each run to two:

```python
# tables.py, lines 118–123
118  def tidy_spacing(plain_text: str) -> str:
119      """Plain text pads cells with long runs of spaces; shrink each run to two."""
120      lines = []
121      for line in plain_text.strip().splitlines():
122          lines.append(RUN_OF_SPACES.sub("  ", line.strip()))
123      return "\n".join(lines)
```

### Problem 2: Words cut in half

![Split words in Table II](images/parsing/02-split-words.png)

#### What's going on

No glued rows this time (only 1 of 34), so Problem 1's check misses it. But the parser cut "Method" across two columns (`Meth` | `od`), and cut the citation lists mid-bracket: `[3], [` in one cell, `4], [22]` in the next.

#### How we deal with it

**Spot it:** compare words. The plain text of the same area says "Method"; the parser's table says "Meth" and "od". A word in the parser's table that **isn't** in the plain text was made by cutting. If at least 1 word in 100 is like that, the table is broken.

| Table | Words | Made-up words |
|---|---|---|
| Table I (Problem 1) | 630 | 70 (11%) |
| Table II (this one) | 354 | 7 (2%) |
| Every healthy table | — | 0 |

**Fix it:** same as Problem 1: use the plain text.

#### In the code

`tables.py`, `has_made_up_words`:

```python
# tables.py, lines 106–115
106      table_words = WORD.findall(strip_markup(table_markdown))
107      if not table_words:
108          return False
109  
110      real_words = set(WORD.findall(plain_text))
111      made_up = 0
112      for word in table_words:
113          if word not in real_words:
114              made_up += 1
115      return made_up / len(table_words) >= MADE_UP_WORD_RATIO
```

- **Line 106:** remove formatting from the parser's table, then list its words. `WORD` (line 25) means "a run of letters and digits".
- **Lines 107–108:** a table with no words can't be judged.
- **Line 110:** all the words in the plain text, as a set (fast to look things up in).
- **Lines 111–114:** count the parser's words that aren't in the plain text.
- **Line 115:** broken if at least 1% are like that (`MADE_UP_WORD_RATIO`, line 23).

It's called from `table_is_broken` (line 62) only when the glued-row check said no. Python's `or` stops as soon as one side is true, so for Table I, whose rows are glued, this check never runs.

### Not a problem: a cell with several lines

![Healthy multi-line cell in Table IV](images/parsing/03-healthy-table.png)

#### What's going on

This table is fine. One cell really has four lines, so the parser writes them with `<br>` between them.

#### Why it matters

The first version of the check said "lots of `<br>` means broken", and threw this good table away. With that rule, healthy tables scored up to 100%, higher than the broken Table I (65%).

#### In the code

`tables.py`, `row_is_glued`, line 97: `all("<br>" in cell for cell in cells)`. Only a row where **every** cell has `<br>` counts. Here "RGB" and "Accuracy" don't, so no row of this table counts, and every word is also in the plain text. Both checks say "healthy", and `fix_broken_tables` keeps it (line 45).

---

## Part 2: Reading order on two-column pages

A two-column page should be read down the left column, then down the right.

### Problem 3: Reading across instead of down

![Reading order on page 9, before and after](images/parsing/04-two-column-order.png)

#### What's going on

Left picture: both columns have a gap at about the same height (below 6 on the left, below 9 on the right). The parser treated that gap like a line across the page. It read the top half of both columns (1–9), then the bottom half of both (10–17).

So after paragraph 6, the next text is the top of the right column (7), which belongs to a different section. And the heading "D. Embedding" (10) comes long after where it should.

#### Why it matters

The chunker will use headings to group text. In the wrong order, paragraphs end up under the wrong heading.

#### How we deal with it

**Spot it:** work out the order ourselves from where the blocks sit: everything on the left from top to bottom, then everything on the right. If that's different from the parser's order, the parser got it wrong.

**Fix it:** use our order (right picture): 1–11 down the left, then 12–17 down the right. This happened on survey pages 9, 10 and 16.

#### In the code

`reader.py`, line 37: after tables, the column fix gets the page and its blocks:

```python
# reader.py, line 37
37              blocks = fix_column_order(pdf_page, blocks, report)
```

`columns.py`, `fix_column_order`: the decision:

```python
# columns.py, lines 48–64
48      page_number = pdf_page.number + 1  # PyMuPDF counts pages from 0
49      page_width = pdf_page.rect.width
50  
51      paragraphs = paragraphs_only(blocks)
52      sides = [column_of(block, page_width) for block in paragraphs]
53      if sides.count(Column.LEFT) < 2 or sides.count(Column.RIGHT) < 2:
54          return blocks  # not a two-column page
55  
56      reordered = left_then_right(blocks, page_width)
57      if paragraphs_only(reordered) == paragraphs:
58          return blocks  # the layout model already got it right
59  
60      # Every paragraph is clearly in one column or across the whole page:
61      # the positions leave no doubt, so left-then-right wins on its own.
62      if Column.MIDDLE not in sides:
63          report.order_fixed_on.append(page_number)
64          return reordered
```

- **Lines 48–49:** the page number for the report (PyMuPDF counts from 0) and the page width.
- **Line 51:** only judge by blocks with at least 40 characters (`MIN_PARAGRAPH_CHARS`, line 27). Headings like "D. Embedding" are too short and too easily a few points off.
- **Line 52:** which column each of those paragraphs is in.
- **Lines 53–54:** fewer than 2 paragraphs on either side: not a two-column page, leave it alone.
- **Line 56:** our left-then-right order, for **all** blocks, so short headings move along with their paragraphs.
- **Lines 57–58:** if the paragraphs are already in that order, the layout model got it right.
- **Lines 62–64:** if every paragraph is clearly left, right, or across the full page, our order wins. Page 9 ends here.

`columns.py`, `paragraphs_only`:

```python
# columns.py, lines 75–81
75  def paragraphs_only(blocks: list[Block]) -> list[Block]:
76      """The blocks long enough to judge reading order by."""
77      paragraphs = []
78      for block in blocks:
79          if len(block.text.strip()) >= MIN_PARAGRAPH_CHARS:
80              paragraphs.append(block)
81      return paragraphs
```

`columns.py`, `column_of`: which column a block is in:

```python
# columns.py, lines 84–97
84  def column_of(block: Block, page_width: float) -> Column:
85      middle = page_width / 2
86      reaches_into_left = block.left < middle - CROSSING_MARGIN
87      reaches_into_right = block.right > middle + CROSSING_MARGIN
88  
89      if reaches_into_left and reaches_into_right:
90          if block.width >= FULL_WIDTH_RATIO * page_width:
91              return Column.FULL
92          return Column.MIDDLE
93  
94      centre = (block.left + block.right) / 2
95      if centre < middle:
96          return Column.LEFT
97      return Column.RIGHT
```

- **Line 85:** the middle of the page (306 on page 9).
- **Lines 86–89:** does the block reach at least 20 points (`CROSSING_MARGIN`) past the middle on **both** sides?
- **Lines 90–92:** if so, it's `FULL` when it's at least 60% of the page wide (`FULL_WIDTH_RATIO`), else `MIDDLE`.
- **Lines 94–97:** otherwise, whichever side its centre is on.

`columns.py`, `left_then_right`: our order:

```python
# columns.py, lines 100–124
100  def left_then_right(blocks: list[Block], page_width: float) -> list[Block]:
101      """Read the left column, then the right. A block across the page starts a new section."""
102      result: list[Block] = []
103      left: list[Block] = []
104      right: list[Block] = []
105  
106      for block in sorted(blocks, key=top_edge):
107          side = column_of(block, page_width)
108          if side == Column.LEFT:
109              left.append(block)
110          elif side == Column.RIGHT:
111              right.append(block)
112          else:
113              # A block across the page: finish the section above it first.
114              result += sorted(left, key=top_edge) + sorted(right, key=top_edge)
115              left = []
116              right = []
117              result.append(block)
118  
119      result += sorted(left, key=top_edge) + sorted(right, key=top_edge)
120      return result
121  
122  
123  def top_edge(block: Block) -> float:
124      return block.top
```

- **Lines 102–104:** the result, and two lists collecting the current left and right blocks.
- **Line 106:** go through the blocks from the top of the page down. `top_edge` (line 123) tells `sorted` to sort by each block's top.
- **Lines 108–111:** collect each block on its side.
- **Lines 112–117:** a block across the page (a title, a wide table) ends a section: add the left blocks top to bottom, then the right blocks, empty both lists, then add the wide block.
- **Line 119:** add whatever is left at the bottom of the page, the same way.

### Problem 4: The file stores the text in the wrong order too

![A PDF that stores the right column first](images/parsing/05-stored-out-of-order.png)

#### What's going on

A PDF file stores its text in some order, usually the reading order, which makes it a useful second opinion. This test PDF stores the right column **first** (middle picture: 2–7 are on the right). And the parser read across, too (left picture).

#### How we deal with it

On a clear-cut two-column page (every block clearly left or right), we trust our left-then-right order and don't ask the file (right picture). That's why the file's order is only a tie-breaker.

#### In the code

`columns.py`, lines 62–64 (shown in Problem 3): `if Column.MIDDLE not in sides:` returns our order straight away. The file's order is never looked at on this page.

### Problem 5: A table that's wide, but not full-width

![A narrower table on a two-column page](images/parsing/07-narrow-table-vote.png)

#### What's going on

This table crosses the middle of the page but isn't as wide as the page. Is it part of a column, or across both? The page isn't clear-cut any more.

#### How we deal with it

We have three opinions on the order:

1. The parser's order
2. Our left-then-right order
3. The order the file stores its text in

On a clear-cut page, opinion 2 wins on its own (Problems 3 and 4). On a page like this, opinion 2 wins only if opinion 3 agrees. Here it does, so the Conclusion paragraph at the bottom left moves before the right column.

#### In the code

`columns.py`, `fix_column_order`, the end:

```python
# columns.py, lines 66–72
66      # Not clear-cut: use left-then-right only if the file's order agrees.
67      if file_order_agrees(pdf_page, reordered):
68          report.order_fixed_on.append(page_number)
69          return reordered
70  
71      report.order_uncertain_on.append(page_number)
72      return blocks
```

- **Lines 67–69:** if the file stores the paragraphs in the same order as ours, use our order.
- **Lines 71–72:** otherwise, see Problem 6.

`columns.py`, `file_order_agrees`:

```python
# columns.py, lines 127–137
127  def file_order_agrees(pdf_page: pymupdf.Page, ordered: list[Block]) -> bool:
128      """True if the file stores the paragraphs' text in the same order as `ordered`."""
129      file_boxes = stored_text_boxes(pdf_page)
130  
131      positions = []
132      for paragraph in paragraphs_only(ordered):
133          position = position_in_file(paragraph, file_boxes)
134          if position is not None:
135              positions.append(position)
136  
137      return positions == sorted(positions)
```

- **Line 129:** the file's text boxes, in stored order.
- **Lines 131–135:** for each paragraph, in our order, find where its text sits in the file.
- **Line 137:** if those positions only ever go up, the file reads the paragraphs in our order.

`columns.py`, `stored_text_boxes` and `position_in_file`:

```python
# columns.py, lines 140–158
140  def stored_text_boxes(pdf_page: pymupdf.Page) -> list[BBox]:
141      """The rectangles of the page's text, in the order the file stores them."""
142      boxes = []
143      for stored_block in pdf_page.get_text("blocks"):
144          boxes.append(tuple(stored_block[:4]))  # the rest is text and ids
145      return boxes
146  
147  
148  def position_in_file(block: Block, file_boxes: list[BBox]) -> int | None:
149      """Position of the first stored text box whose centre lies inside the block."""
150      for position, box in enumerate(file_boxes):
151          centre_x = (box[0] + box[2]) / 2
152          centre_y = (box[1] + box[3]) / 2
153          left, top, right, bottom = block.bbox
154          inside_x = left - MATCH_MARGIN <= centre_x <= right + MATCH_MARGIN
155          inside_y = top - MATCH_MARGIN <= centre_y <= bottom + MATCH_MARGIN
156          if inside_x and inside_y:
157              return position
158      return None
```

- **Lines 142–145:** PyMuPDF's own list of the page's text blocks, in the order the file stores them; keep just each one's rectangle.
- **Lines 150–157:** the position of the first stored box whose centre is inside the block, with 2 points of slack (`MATCH_MARGIN`).
- **Line 158:** `None` if nothing matches (a picture, say).

### Problem 6: Three columns

![A three-column newsletter](images/parsing/06-three-columns.png)

#### What's going on

Our left-then-right rule only knows two columns. On a three-column page it makes nonsense (left picture: X000, then Y000, then X100, then Z000…). The parser got this page right (right picture).

#### How we deal with it

The middle column crosses the centre of the page and is narrow, so the page isn't clear-cut. The file's order doesn't agree with our zigzag. With no agreement, we keep the parser's order and mark the page "uncertain" in the report.

#### In the code

- `columns.py`, `column_of`, line 92: the middle column's blocks cross the centre but are only about 25% of the page wide, so they're `MIDDLE`.
- Lines 62–64 don't apply (there are `MIDDLE` blocks), and lines 67–69 don't either (the file disagrees).
- **Lines 71–72:** note the page as uncertain in the report, and return the blocks in the layout model's order, unchanged.

---

## Part 3: References

A research paper ends with its reference list. In the survey that's about a fifth of the paper: 182 entries. Every entry is full of words that match questions (paper titles about RAG), but none of them answers anything. Left in, they'd beat the real explanations in search. So we remove them.

### Problem 7: Where the references start

![References starting on page 17](images/parsing/08-references-start.png)

#### What's going on

Page 17 starts with the end of the Conclusion (green), then the References heading, then entries (red).

#### How we deal with it

Find the References heading. Keep everything above it on that page. Below it, and on every page after, remove the entries. An entry is easy to spot: it starts with a number in brackets, like `[1]`.

#### In the code

`reader.py`, lines 41 and 44: formatting is removed (line 41) **before** looking for the heading (line 44), because the parser sometimes writes it in bold (`## **References**`), which the pattern wouldn't match.

`references.py`, `remove_references`:

```python
# references.py, lines 29–44
29      start = find_references_page(pages)
30      if start is None:
31          return pages
32  
33      report.references_start = pages[start].number
34      heading_page = pages[start]
35      heading = REFERENCES_HEADING.search(heading_page.text)
36      text_above = heading_page.text[: heading.start()]
37      text_below = heading_page.text[heading.end() :]
38  
39      result = pages[:start]  # pages before the heading stay as they are
40      heading_page_text = text_above + "\n\n" + drop_entries(text_below)
41      result.append(Page(heading_page.number, strip_markup(heading_page_text)))
42      for page in pages[start + 1 :]:
43          result.append(Page(page.number, strip_markup(drop_entries(page.text))))
44      return result
```

- **Lines 29–31:** find the first page with a References heading; if there's none, change nothing.
- **Line 33:** note the page in the report.
- **Lines 34–37:** on that page, split the text at the heading: above and below.
- **Line 39:** pages before the heading page stay as they are.
- **Lines 40–41:** the heading page keeps the text above the heading; below it, only entries are removed.
- **Lines 42–43:** every page after it: remove entries from the whole page.

`references.py`, `find_references_page`:

```python
# references.py, lines 47–52
47  def find_references_page(pages: list[Page]) -> int | None:
48      """Index of the first page with a References heading, or None."""
49      for index, page in enumerate(pages):
50          if REFERENCES_HEADING.search(page.text):
51              return index
52      return None
```

- `REFERENCES_HEADING` (lines 15–18) matches a heading that says "References" or "Bibliography".
- `enumerate` gives each page with its index, like a Java `for (int i = 0; ...)` loop.

`references.py`, `drop_entries`:

```python
# references.py, lines 55–61
55  def drop_entries(text: str) -> str:
56      """Remove the paragraphs that are reference entries; keep all others."""
57      kept = []
58      for paragraph in BLANK_LINE.split(text):
59          if not is_reference_entry(paragraph):
60              kept.append(paragraph)
61      return "\n\n".join(kept)
```

- **Line 58:** split the text into paragraphs at blank lines.
- **Lines 59–60:** keep the paragraphs that aren't entries.
- **Line 61:** join them back together.

`references.py`, `is_reference_entry`, the first test:

```python
# references.py, lines 65–67
65      # A whole entry starts with its number: "[12] A. Author, ...".
66      if ENTRY_START.match(paragraph):
67          return True
```

- `ENTRY_START` (line 19) matches a paragraph starting with `[12]` or `- [12]`.

### Problem 8: An entry split across columns

![Reference 111 split across two columns](images/parsing/09-split-citation.png)

#### What's going on

Entry [111] starts at the bottom of the left column and finishes at the top of the right column. The parser made the end into its own paragraph, without the `[111]`:

```
of the Association for Computational Linguistics, vol. 7, pp. 453–466, 2019.
```

#### How we deal with it

It has no `[111]`, so the first test misses it. But after the References heading, a short paragraph (under 300 characters) that has a year in it is almost certainly the end of an entry: the year is the last thing in an entry, so the cut-off end carries it. In the survey's body text, no real paragraph is that short and has a year.

#### In the code

`references.py`, `is_reference_entry`, the second test:

```python
# references.py, lines 68–71
68      # The end of an entry split by a page or column break: short, ends with the year.
69      is_short = len(paragraph) < LEFTOVER_MAX_CHARS
70      has_year = YEAR.search(paragraph) is not None
71      return is_short and has_year
```

- Under `LEFTOVER_MAX_CHARS` (300, line 24) **and** contains a year. `YEAR` (line 20) matches a whole number from 1900 to 2099.

### Problem 9: Real text after the References heading

![The Conclusion read after the References heading](images/parsing/10-conclusion-after-references.png)

#### What's going on

In this test paper, the References heading (right column) sits higher on the page than "4 Conclusion" (left column). The parser read the heading first, so in its text the whole Conclusion comes **after** "References".

#### Why it matters

The simple approach, "delete everything after References", would delete the Conclusion.

#### How we deal with it

Never delete everything. After the heading, remove only paragraphs that look like entries. The Conclusion has no `[n]` and no year, so it stays. Tables placed after the heading stay for the same reason.

#### In the code

`references.py`, `drop_entries`, lines 59–60: keeps every paragraph for which `is_reference_entry` says no. Nothing is cut by position.

### Pages with only references

Survey pages 18–21 are only entries. After removing them nothing is left, so `skip_empty_pages` (`reader.py`, line 45) drops those pages and lists them as empty in the report.

---

## Part 4: Pages we skip

### Problem 10: Contents pages

![A contents page](images/parsing/11-contents-page.png)

#### What's going on

A contents page is a list of chapter names and page numbers with dotted lines. It doesn't help answer questions, and the parser even made it into a broken table.

#### How we deal with it

If a page has a heading that says "Contents", skip it.

#### In the code

`page_filters.py`, `skip_contents_pages`:

```python
# page_filters.py, lines 13–21
13  def skip_contents_pages(pages: list[Page], report: ParseReport) -> list[Page]:
14      """Drop "Contents" pages: chapter names and dotted lines only add noise."""
15      kept = []
16      for page in pages:
17          if CONTENTS_HEADING.search(page.text):
18              report.contents_pages.append(page.number)
19          else:
20              kept.append(page)
21      return kept
```

- `CONTENTS_HEADING` (lines 7–10) matches a heading that says "Contents" or "Table of Contents".
- **Lines 17–18:** a contents page goes in the report instead of the result.
- **Lines 19–20:** every other page is kept.

It runs from `reader.py`, line 43.

### Problem 11: Pages with no text

![A picture-only slide and a scanned page](images/parsing/13-empty-pages.png)

#### What's going on

Some pages have nothing to read: a slide that's only a picture, a blank page between chapters, or a scanned page (a photo of paper, with no text inside the file).

#### How we deal with it

They come out empty, so they're skipped and listed in the report. If **every** page of a PDF is empty, it's almost certainly scanned. We don't read scanned PDFs: that needs OCR (reading text out of images), which is slow and out of scope.

#### In the code

- `layout.py`, line 16: `use_ocr=False`, so a scanned page gives no text and no blocks.
- `reader.py`, line 40: `join_blocks(blocks) if blocks else layout_page.text`: with no blocks, use the page's full text, which is empty.
- `page_filters.py`, `skip_empty_pages`:

```python
# page_filters.py, lines 24–32
24  def skip_empty_pages(pages: list[Page], report: ParseReport) -> list[Page]:
25      """Drop pages with no text: pictures only, blank, scanned, or only references."""
26      kept = []
27      for page in pages:
28          if page.text:
29              kept.append(page)
30          else:
31              report.empty_pages.append(page.number)
32      return kept
```

- **Line 28:** in Python, an empty string counts as false, so `if page.text:` means "if the page has any text".

---

## Part 5: Cleaning the text

### Problem 12: Formatting marks

![Superscripts and formatting on page 1](images/parsing/12-markup.png)

#### What's going on

The parser writes formatting into the text:

| In the PDF | In the parser's text | After cleaning |
|---|---|---|
| Gao with a small "a" above | `Gao<sup>a</sup>` | `Gao` |
| *Abstract* in bold italics | `**_Abstract_**` | `Abstract` |
| A cell with two lines | `Retrieval<br>Data Type` | `Retrieval Data Type` |
| An underlined caption | `<u>Table 3</u>` | `Table 3` |
| An indented note | `> 1Resources are available at…` | `1Resources are available at…` |

#### Why it matters

To a search engine, `**Abstract**` and `Abstract` are different words. The marks also waste space in chunks.

#### How we deal with it

Remove every mark, keep the words. Headings keep their `#` (`## A. Naive RAG`), because the chunker will need them to find sections. Words with underscores like `max_wal_size` are left alone: only underscores around a whole word mean italics.

#### In the code

`cleaning.py`, the patterns:

```python
# cleaning.py, lines 5–21
 5  # Text the layout model found inside a diagram, wrapped in HTML comments. It is
 6  # read in rows straight across the whole diagram, so it comes out as noise.
 7  PICTURE_TEXT = re.compile(
 8      r"<!-- Start of picture text -->.*?<!-- End of picture text -->",
 9      re.DOTALL,  # let . match newlines too: the diagram text spans many lines
10  )
11  # An invisible "soft hyphen" (U+00AD) marks where a word was split across lines:
12  # "exam-" + "ple". Remove it and the space after it, joining the word again.
13  SOFT_HYPHEN = re.compile(r"\u00ad\s+")
14  SUPERSCRIPT = re.compile(r"<sup>.*?</sup>")  # author and footnote markers: Gao<sup>a</sup>
15  UNDERLINE = re.compile(r"</?u>")  # <u>Medical</u>
16  LINE_BREAK = re.compile(r"<br\s*/?>")  # line breaks inside table cells
17  BOLD = re.compile(r"\*\*(.+?)\*\*")  # **text** -> text
18  ITALIC = re.compile(r"(?<!\w)_(.+?)_(?!\w)")  # _text_ -> text, leaves snake_case alone
19  QUOTE_MARKER = re.compile(r"^>\s?", re.MULTILINE)  # "> " before affiliations and footnotes
20  TRAILING_SPACES = re.compile(r"[ \t]+$", re.MULTILINE)
21  EXTRA_BLANK_LINES = re.compile(r"\n{3,}")
```

`cleaning.py`, `strip_markup`:

```python
# cleaning.py, lines 32–42
32      text = PICTURE_TEXT.sub("", text)
33      text = SOFT_HYPHEN.sub("", text)
34      text = SUPERSCRIPT.sub("", text)
35      text = UNDERLINE.sub("", text)
36      text = LINE_BREAK.sub(" ", text)
37      text = BOLD.sub(r"\1", text)
38      text = ITALIC.sub(r"\1", text)
39      text = QUOTE_MARKER.sub("", text)
40      text = TRAILING_SPACES.sub("", text)
41      text = EXTRA_BLANK_LINES.sub("\n\n", text)
42      return text.strip()
```

- **Line 32:** remove diagram text (see Problem 13).
- **Line 33:** join words split by an invisible soft hyphen (see Problem 13).
- **Line 34:** remove superscripts, with what's inside them.
- **Line 35:** remove `<u>` and `</u>`.
- **Line 36:** turn `<br>` into a space.
- **Lines 37–38:** remove `**` and `_` around words, keeping the words.
- **Line 39:** remove `> ` at the start of lines.
- **Lines 40–41:** tidy up: no spaces at line ends, at most one blank line in a row.
- **Line 42:** no blank space at the start or end of the page.

The order matters in two places: superscripts go before bold (a `**` footnote marker would otherwise pair with the next bold marker), and lines 40–41 go last (removing marks leaves spaces and empty lines behind).

`layout.py`, `join_blocks`: before cleaning, the blocks are joined with a blank line between each:

```python
# layout.py, line 54
54      return "\n\n".join(block.text.strip() for block in blocks)
```

That keeps every heading on its own line, even when blocks were reordered.

### Problem 13: Diagram text and soft hyphens

Found by running an 87-page ESP32-S3 hardware datasheet through the pipeline.

#### What's going on

**Diagrams.** When a diagram's labels are real text (you can select them in a PDF viewer), the layout model keeps them, wrapped in markers:

```
<!-- Start of picture text -->
Espressif ESP32-S3 Wi-Fi + Bluetooth LE SoC CPU and Memory RF Wireless Digital Circuits Xtensa LX7 CPU
2.4 GHz Receiver Wi-Fi MAC Cache ... Peripherals Security GPIO UART SHA SPI0/1 I2C RSA ...
<!-- End of picture text -->
```

It reads the labels in rows straight across the whole diagram, so which box belongs to which group is lost ("Security GPIO UART SHA": GPIO isn't a security block). In the datasheet, one pin diagram became an 11,200-character wall of labels, and another came out as garbled symbols.

**Soft hyphens.** Some PDFs mark where a word was split across two lines with an invisible character, the soft hyphen. It comes out as `exam` + soft hyphen + space + `ple`, and the word breaks into two pieces that search won't match.

#### How we deal with it

- **Diagram text is removed**, markers and all. Images are out of scope, and diagrams are treated the same way. The text around a diagram usually names the same parts.
- **Soft hyphens are removed together with the space after them**, so the word is whole again: `example`.

The same rule also drops equations that the layout model laid out as pictures. That's fine: they weren't readable as text anyway.

#### In the code

`cleaning.py`, lines 5–13 (shown above with the other patterns):

- `PICTURE_TEXT` matches from the start marker to the **nearest** end marker. `.*?` takes as little as possible, so two diagrams on one page are removed separately, not together with the text between them. `re.DOTALL` lets `.` match line breaks too, because diagram text spans many lines.
- `SOFT_HYPHEN` matches the soft-hyphen character (`\u00ad`) followed by any spaces or line breaks.
- They run first in `strip_markup` (lines 32–33), before anything else changes the text.

---

## Summary

| # | Problem | Seen in | What we do | Where in the code |
|---|---|---|---|---|
| 0 | Page split into blocks | Every page | Layout model, once per PDF | `layout.py` `run_layout_model`, `blocks_from_layout` |
| 1 | Table rows glued together | Survey Table I | Replace with plain text | `tables.py` `fix_broken_tables`, `has_glued_rows`, `row_is_glued` |
| 2 | Table words cut in half | Survey Table II, contents page | Replace with plain text | `tables.py` `has_made_up_words` |
| — | Healthy multi-line cells | Survey Table IV | Keep the table | `tables.py` line 97 |
| 3 | Two columns read across | Survey pages 9, 10, 16 | Read left column, then right | `columns.py` `fix_column_order` lines 48–64, `column_of`, `left_then_right` |
| 4 | File stores columns wrongly | Test PDF | Still read left, then right | `columns.py` lines 62–64 |
| 5 | Wide-but-not-full table | Test paper | Reorder only if the file agrees | `columns.py` lines 67–69, `file_order_agrees` |
| 6 | Three columns | Test newsletter | Keep the parser's order, mark "uncertain" | `columns.py` lines 71–72 |
| 7 | Reference list | Survey pages 17–21 | Remove entries, keep text above the heading | `references.py` `remove_references`, `drop_entries` |
| 8 | Entry split across columns | Survey pages 19, 20 | Remove short paragraphs with a year | `references.py` lines 69–71 |
| 9 | Real text after "References" | Test paper | Keep paragraphs that aren't entries | `references.py` lines 59–60 |
| 10 | Contents page | Test textbook | Skip the page | `page_filters.py` `skip_contents_pages` |
| 11 | Pages with no text | Slides, blank and scanned pages | Skip and report | `layout.py` line 16; `page_filters.py` `skip_empty_pages` |
| 12 | Formatting marks | Every page | Remove the marks, keep the words | `cleaning.py` `strip_markup` |
| 13 | Diagram text, soft hyphens | Hardware datasheet | Remove diagram text; rejoin split words | `cleaning.py` lines 7–13, 32–33 |