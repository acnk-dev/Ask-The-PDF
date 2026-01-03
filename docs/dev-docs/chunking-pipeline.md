# The Chunking Pipeline, Explained With Examples

**Date:** 3 January 2026

How cleaned pages become chunks, one step at a time, with a worked example for each rule and the exact code that does it. The examples were produced by running the real chunker on small hand-written pages, or come from the RAG survey (`test1.pdf`) and the Berkshire Hathaway annual report (`test4.pdf`).

Why the numbers are what they are (1,000 characters, sentence overlap, the section path) is explained in `chunking-decisions.md`. This guide is about **how** the code does it.

Each section has the same shape:

1. **What happens**, in plain English.
2. **Example**: input and real output.
3. **In the code**: the file, the lines, and what each line does.

Line numbers match the files in `app/chunking/`.

---

## Overview

```mermaid
flowchart TD
    A["Pages from read_pdf()"] --> B["pieces.py: split each page into headings, tables and paragraphs"]
    B --> C{"heading?"}
    C -- yes --> D["close the current chunk; update the section path"]
    C -- no --> E["splitting.py: split the piece if it's over max_chars"]
    E --> F{"fits in the current chunk?"}
    F -- yes --> G["add it"]
    F -- no --> H["close the chunk, keep its last sentence as overlap, start a new one"]
    H --> G
    G --> I["end of page: close the chunk"]
    D --> I
    I --> J["list of Chunk(index, page_number, section, text)"]
```

### The settings

| Setting | Value | Where |
|---|---|---|
| `chunk_max_chars` | 1,000 | `app/config.py` |
| `chunk_overlap_sentences` | 1 | `app/config.py` |
| `OVERLAP_MAX_CHARS` | 500 | `splitting.py`, line 14 |
| `MAX_SECTION_DEPTH` | 2 | `chunker.py`, line 20 |

### What a chunk is

```python
# models.py, lines 15–29
15  @dataclass(frozen=True)
16  class Chunk:
17      """A piece of a document small enough to embed and to put in a prompt."""
18  
19      index: int  # position in the whole document, from 0
20      page_number: int  # the page this chunk's text comes from
21      section: str  # headings above it, e.g. "III. RETRIEVAL > D. Embedding"; "" before the first
22      text: str  # overlap from the previous chunk + this chunk's content
23  
24      @property
25      def text_for_embedding(self) -> str:
26          """The section path in front of the text, so the vector knows the topic."""
27          if not self.section:
28              return self.text
29          return f"{self.section}\n\n{self.text}"
```

- **Line 19:** its position in the whole document, from 0. Used later to sort results and to find a chunk's neighbours.
- **Line 20:** the page to cite.
- **Line 21:** the section path (Step 6).
- **Line 22:** the chunk's text, including the overlap at the start (Step 5).
- **Lines 24–29:** what actually gets embedded: the section path, a blank line, then the text. `@property` makes it read like a field: `chunk.text_for_embedding`.

---

## Step 1: A page becomes pieces

### What happens

The PDF pipeline puts every heading, paragraph and table in its own block, separated by blank lines. So the chunker cuts each page at blank lines and labels every block:

- A **heading** is a single line starting with `#`. Its level is the number of `#`s.
- A **table** is any block with line breaks inside it. The PDF pipeline joins each paragraph into one line, so line breaks mean rows: a Markdown table, a broken table replaced with plain text, or a code block.
- Everything else is a **paragraph**.

### Example

```
## B. Advanced RAG

Advanced RAG introduces improvements.

|Metric|Score|
|---|---|
|Hit@5|0.8|

CoG [29]  Wikipedia  Text
DenseX [30]  FactoidWiki  Text
```

becomes

```
Piece(kind="heading",   level=2, text="B. Advanced RAG")
Piece(kind="paragraph", level=0, text="Advanced RAG introduces improvements.")
Piece(kind="table",     level=0, text="|Metric|Score|\n|---|---|\n|Hit@5|0.8|")
Piece(kind="table",     level=0, text="CoG [29]  Wikipedia  Text\nDenseX [30]  FactoidWiki  Text")
```

The heading keeps its text without the `##`. The plain-text table counts as a table too, because it has line breaks.

### In the code

`pieces.py`:

```python
# pieces.py, lines 7–8
7  BLANK_LINE = re.compile(r"\n\s*\n")
8  HEADING = re.compile(r"^(#{1,6})\s+(.+)$")  # "## A. Naive RAG" -> level 2, "A. Naive RAG"
```

- **Line 7:** a blank line, even one with stray spaces on it.
- **Line 8:** one to six `#`s, a space, then the heading text. The brackets capture the `#`s (group 1) and the text (group 2).

```python
# pieces.py, lines 11–41
11  def split_into_pieces(page_text: str) -> list[Piece]:
12      """One piece per block of text between blank lines.
13  
14      The PDF pipeline puts every heading, paragraph and table in its own block,
15      so blank lines are where pieces begin and end.
16      """
17      pieces = []
18      for block in BLANK_LINE.split(page_text):
19          block = block.strip()
20          if not block:
21              continue
22  
23          heading = HEADING.match(block)
24          if heading and "\n" not in block:
25              level = len(heading.group(1))
26              pieces.append(Piece(kind="heading", text=heading.group(2).strip(), level=level))
27          elif is_table(block):
28              pieces.append(Piece(kind="table", text=block))
29          else:
30              pieces.append(Piece(kind="paragraph", text=block))
31      return pieces
32  
33  
34  def is_table(block: str) -> bool:
35      """A block with line breaks is table-like.
36  
37      The PDF pipeline joins each paragraph into a single line, so line breaks
38      inside a block mean rows: a Markdown table (lines starting with "|"), a
39      broken table that was replaced with plain text, or a code block.
40      """
41      return "\n" in block
```

- **Line 18:** cut the page at blank lines.
- **Lines 19–21:** skip empty blocks.
- **Lines 23–26:** a single-line block that matches the heading pattern is a heading. Its level is how many `#`s group 1 caught.
- **Lines 27–28:** a block with line breaks is a table.
- **Lines 29–30:** anything else is a paragraph.
- **Line 41:** the whole table test is "does it contain a line break?". That works because of how the PDF pipeline writes paragraphs (checked on 5 PDFs: every multi-line block was a table or code).

---

## Step 2: Packing pieces into chunks

### What happens

Pieces are added to the current chunk one after another, as long as the chunk stays within `max_chars` (1,000). When the next piece won't fit, the chunk is closed and a new one starts. A paragraph boundary is where a chunk **prefers** to end, but paragraphs don't force a new chunk.

### Example

With `max_chars = 200` (smaller, so the example stays short), three paragraphs of 92, 74 and 82 characters:

```
[0] page 3, section "A. Naive RAG"
P1 aaaaaaaa...aaaa.                    (92)

P2 bbbbbbbb...bbbb.                    (74)       P1 + P2 = 168: fits

[1] page 3, section "A. Naive RAG"
P2 bbbbbbbb...bbbb.                    ← overlap: the last sentence of chunk 0 (Step 5)

P3 cccccccc...cccc.                    (82)       P1 + P2 + P3 = 252: too big, so P3 starts chunk 1
```

### In the code

`chunker.py`, inside `make_chunks`:

```python
# chunker.py, lines 46–59
46              is_table = piece.kind == "table"
47              for text in split_to_fit(piece, max_chars):
48                  # Adding this text would make the chunk too long: close it first.
49                  if parts and len(PART_SEPARATOR.join(parts + [text])) > max_chars:
50                      overlap = overlap_from(parts, last_part_is_table, overlap_sentences)
51                      save_chunk(chunks, page.number, headings, lead_in, parts)
52                      parts = []
53                      lead_in = ""
54  
55                  # A new chunk starts with the overlap, unless it starts with a table.
56                  if not parts and not is_table:
57                      lead_in = overlap
58                  parts.append(text)
59                  last_part_is_table = is_table
```

- **Line 46:** remember whether this piece is a table (overlap rules need it).
- **Line 47:** `split_to_fit` returns the piece as one text, or several if it's too long (Step 4).
- **Line 49:** would the chunk, with this text added, be over `max_chars`? `PART_SEPARATOR.join(...)` counts the blank lines between parts too. `if parts` skips the check for an empty chunk, so a text always goes somewhere.
- **Lines 50–53:** if so: remember the overlap, save the chunk, and start empty.
- **Lines 56–57:** a fresh chunk starts with the overlap, unless it starts with a table (Step 5).
- **Lines 58–59:** add the text.

`chunker.py`, `save_chunk`:

```python
# chunker.py, lines 69–89
69  def save_chunk(
70      chunks: list[Chunk],
71      page_number: int,
72      headings: list[Piece],
73      lead_in: str,
74      parts: list[str],
75  ) -> None:
76      """Add the chunk being built to `chunks`, if it has any content."""
77      if not parts:
78          return
79  
80      content = PART_SEPARATOR.join(parts)
81      text = lead_in + PART_SEPARATOR + content if lead_in else content
82      chunks.append(
83          Chunk(
84              index=len(chunks),
85              page_number=page_number,
86              section=section_path(headings),
87              text=text,
88          )
89      )
```

- **Lines 77–78:** nothing collected, nothing saved. This is what stops a heading at the bottom of a page from becoming an empty chunk.
- **Line 80:** the parts joined with blank lines.
- **Line 81:** the overlap in front, if there is one.
- **Line 84:** the index is simply how many chunks exist so far.
- **Line 86:** the section path at this moment (Step 6).

---

## Step 3: What always starts a new chunk

### What happens

Two things close the current chunk no matter how small it is:

- **A heading**, so a chunk never mixes two sections.
- **The end of a page**, so every chunk has exactly one page to cite.

### Example

```
## Setup                                       ← heading: chunk closes
First sentence of setup. Setup ends with this sentence.
--- page break ---                             ← page end: chunk closes
Continues on page two.
```

gives one chunk for page 1 and a new one for page 2, both under "Setup".

### In the code

`chunker.py`, headings:

```python
# chunker.py, lines 35–42
35              if piece.kind == "heading":
36                  save_chunk(chunks, page.number, headings, lead_in, parts)
37                  parts = []
38                  lead_in = ""
39                  overlap = ""  # a new section starts fresh: no overlap across a heading
40                  headings = add_heading(headings, piece, previous_was_heading)
41                  previous_was_heading = True
42                  continue
```

- **Line 36:** save whatever was collected under the previous heading.
- **Lines 37–38:** start empty.
- **Line 39:** no overlap across a heading (Step 5).
- **Line 40:** update the section path (Step 6).
- **Line 42:** `continue`: a heading is never chunk text itself.

`chunker.py`, page ends:

```python
# chunker.py, lines 61–64
61          # The end of a page closes the chunk; its overlap may carry onto the next page.
62          if parts:
63              overlap = overlap_from(parts, last_part_is_table, overlap_sentences)
64          save_chunk(chunks, page.number, headings, lead_in, parts)
```

- **Lines 62–63:** remember the overlap. It's allowed to carry onto the next page.
- **Line 64:** save the page's last chunk.

`parts`, `lead_in` and `last_part_is_table` are created fresh for each page (lines 30–32), while `headings` and `overlap` live outside the page loop (lines 25–26), so they carry across pages.

---

## Step 4: Pieces that are too long

### What happens

A piece over `max_chars` is split before packing:

| Piece | Split into |
|---|---|
| Paragraph | Groups of whole sentences. A single sentence over the limit is cut at spaces |
| Markdown table | Groups of rows, each starting with the **header row and the `\|---\|` line** |
| Plain-text table or code | Groups of whole lines (there's no header to repeat) |

### Examples

A paragraph, with a 50-character limit:

```
"First sentence is here. Second one is a bit longer than the first. Third closes it."
→ ["First sentence is here.",
   "Second one is a bit longer than the first.",
   "Third closes it."]
```

A Markdown table, with a 45-character limit: the header repeats in every part, so each part still says what its columns mean:

```
|Metric|Score|            |Metric|Score|            |Metric|Score|
|---|---|                 |---|---|                 |---|---|
|Hit@5|0.80|              |MRR|0.65|                |NDCG|0.71|
```

A plain-text table, with a 60-character limit: whole lines, no header:

```
["CoG [29]  Wikipedia  Text\nDenseX [30]  FactoidWiki  Text",
 "EAR [31]  Dataset-base  Text"]
```

### In the code

`splitting.py`, `split_to_fit`, which picks the right splitter:

```python
# splitting.py, lines 17–23
17  def split_to_fit(piece: Piece, max_chars: int) -> list[str]:
18      """The piece's text, split into parts of at most max_chars if it is longer."""
19      if len(piece.text) <= max_chars:
20          return [piece.text]
21      if piece.kind == "table":
22          return split_table(piece.text, max_chars)
23      return split_paragraph(piece.text, max_chars)
```

`splitting.py`, `split_paragraph`:

```python
# splitting.py, lines 26–34
26  def split_paragraph(text: str, max_chars: int) -> list[str]:
27      """Group whole sentences into parts; a sentence longer than max_chars is cut at spaces."""
28      units = []
29      for sentence in split_sentences(text):
30          if len(sentence) <= max_chars:
31              units.append(sentence)
32          else:
33              units.extend(pack(sentence.split(" "), max_chars, separator=" "))
34      return pack(units, max_chars, separator=" ")
```

- **Line 29:** split into sentences.
- **Lines 30–31:** a sentence that fits is a unit.
- **Lines 32–33:** one that doesn't is cut into word groups (rare: a "sentence" with no full stops).
- **Line 34:** pack the units into parts.

`splitting.py`, `split_table`:

```python
# splitting.py, lines 37–51
37  def split_table(text: str, max_chars: int) -> list[str]:
38      """Group rows into parts. A Markdown table repeats its header in every part."""
39      lines = text.splitlines()
40  
41      is_markdown = len(lines) > 2 and lines[0].startswith("|") and set(lines[1]) <= set("|-: ")
42      if not is_markdown:
43          # Plain-text tables and code: no header to repeat, just keep lines whole.
44          return pack(lines, max_chars, separator="\n")
45  
46      header = lines[0] + "\n" + lines[1]  # the header row and the |---|---| line under it
47      room_for_rows = max_chars - len(header) - 1
48      parts = []
49      for rows in pack(lines[2:], room_for_rows, separator="\n"):
50          parts.append(header + "\n" + rows)
51      return parts
```

- **Line 41:** a Markdown table has a first line starting with `|`, and a second line made only of `|`, `-`, `:` and spaces (`set(...) <= set(...)` means "every character is one of these").
- **Lines 42–44:** anything else is split by whole lines.
- **Line 46:** the header: the first row plus the separator line.
- **Line 47:** each part has room for `max_chars` minus the header.
- **Lines 49–50:** pack the rows, then put the header in front of each group.

`splitting.py`, `pack`, used by every splitter:

```python
# splitting.py, lines 54–71
54  def pack(units: list[str], max_chars: int, separator: str) -> list[str]:
55      """Join units in order into as few parts as possible, each at most max_chars.
56  
57      A single unit longer than max_chars becomes a part of its own.
58      """
59      parts = []
60      current = ""
61      for unit in units:
62          if not current:
63              current = unit
64          elif len(current) + len(separator) + len(unit) <= max_chars:
65              current += separator + unit
66          else:
67              parts.append(current)
68              current = unit
69      if current:
70          parts.append(current)
71      return parts
```

- **Lines 62–63:** the first unit starts the current part.
- **Lines 64–65:** the next unit joins it if the result fits.
- **Lines 66–68:** otherwise the current part is finished and the unit starts a new one.
- **Lines 69–70:** don't forget the last part.

`splitting.py`, sentences:

```python
# splitting.py, lines 7–9
7  # A sentence ends with . ! or ? followed by whitespace. Abbreviations such as
8  # "e.g. " or "Fig. 2" also match and split a sentence early; harmless for chunking.
9  SENTENCE_END = re.compile(r"(?<=[.!?])\s+")
```

```python
# splitting.py, lines 74–79
74  def split_sentences(text: str) -> list[str]:
75      sentences = []
76      for sentence in SENTENCE_END.split(text.strip()):
77          if sentence:
78              sentences.append(sentence)
79      return sentences
```

- **Line 9:** split after `.`, `!` or `?` followed by any whitespace. `(?<=...)` looks behind without consuming, so the full stop stays with its sentence.

---

## Step 5: Overlap

### What happens

A new chunk starts with the **last whole sentence** of the previous chunk, so a thought cut at a boundary keeps its context. With `chunk_overlap_sentences = 2`, it takes the last two, if they fit in 500 characters.

| Boundary | Overlap? | Why |
|---|---|---|
| Chunk full, same section | Yes | The normal case |
| Page break, same section | Yes | Sentences are cut at page breaks most often |
| After a heading | No | A new section starts fresh |
| Previous chunk ended with a table | No | A table row isn't a sentence |
| New chunk starts with a table | No | A sentence glued to a table helps nothing |

### Example: the survey's abstract

The abstract is longer than 1,000 characters, so it's split at a sentence:

```
Chunk 1 ends:    ...encompassing the Naive RAG, the Advanced RAG, and the Modular RAG. It meticulously
                 scrutinizes the tripartite foundation of RAG frameworks, which includes the retrieval,
                 the generation and the augmentation techniques.

Chunk 2 starts:  It meticulously scrutinizes the tripartite foundation of RAG frameworks, which includes
                 the retrieval, the generation and the augmentation techniques.

                 The paper highlights the state-of-the-art technologies embedded in each of these...
```

Chunk 2's next sentence says "each of **these** critical components". Thanks to the overlap, the chunk says what "these" are.

### Example: the no-overlap rules

With `max_chars = 90`:

```
[0] section "Setup"
First sentence of setup. Setup ends with this sentence.

[1] section "Setup"
Setup ends with this sentence.                                       ← overlap from chunk 0

A second paragraph that is long enough to need its own chunk here.

|A|B|
|---|---|
|1|2|

[2] section "Setup"
After the table text.                                                ← no overlap: chunk 1 ended with a table
```

### Example: a sentence too long for the overlap

A "sentence" longer than 500 characters (a list or legal clause with no full stops) is cut to its last words, starting at a whole word:

```
last sentence:  "Item one, item two, Item one, item two, ... the final item"   (800+ characters)
overlap:        "two, Item one, item two, ... the final item"                   (499 characters)
```

### In the code

`chunker.py`, `overlap_from`:

```python
# chunker.py, lines 119–123
119  def overlap_from(parts: list[str], last_part_is_table: bool, overlap_sentences: int) -> str:
120      """The sentences to carry into the next chunk; none after a table."""
121      if last_part_is_table:
122          return ""
123      return last_sentences(parts[-1], overlap_sentences)
```

- **Lines 121–122:** nothing after a table.
- **Line 123:** otherwise the last sentence(s) of the last part.

`splitting.py`, `last_sentences` and `last_words`:

```python
# splitting.py, lines 82–111
 82  def last_sentences(text: str, count: int) -> str:
 83      """The overlap: the last `count` whole sentences that fit in OVERLAP_MAX_CHARS.
 84  
 85      If even the last sentence is too long, its last words are used instead.
 86      """
 87      sentences = split_sentences(text)
 88      if not sentences or count == 0:
 89          return ""
 90  
 91      last = sentences[-1]
 92      if len(last) > OVERLAP_MAX_CHARS:
 93          return last_words(last, OVERLAP_MAX_CHARS)
 94  
 95      picked = [last]
 96      for sentence in reversed(sentences[:-1]):
 97          if len(picked) == count:
 98              break
 99          if len(" ".join([sentence] + picked)) > OVERLAP_MAX_CHARS:
100              break
101          picked.insert(0, sentence)
102      return " ".join(picked)
103  
104  
105  def last_words(text: str, max_chars: int) -> str:
106      """The end of text, at most max_chars long, starting at a whole word."""
107      tail = text[-max_chars:]
108      first_space = tail.find(" ")
109      if first_space == -1:
110          return tail
111      return tail[first_space + 1 :]
```

- **Lines 88–89:** nothing to take, or overlap turned off (`count == 0`).
- **Lines 91–93:** the last sentence is too long: use its last words instead.
- **Line 95:** start with the last sentence.
- **Lines 96–101:** walk backwards, adding earlier sentences until there are `count` of them or they'd go over 500.
- **Line 107:** the last 500 characters, which usually start mid-word.
- **Lines 108–111:** skip to just after the first space, so the overlap starts at a whole word.

The overlap doesn't count towards `max_chars`, so a chunk can be up to 1,000 + 500 characters. Tables never get overlap, so the long chunks are always prose (about 4 characters per token), safely under BGE's 512 tokens.

---

## Step 6: The section path

### What happens

The chunker keeps a list of the headings above the current position. A new heading replaces every heading at **its level or deeper**, and keeps the ones at **higher** levels. Every chunk is stamped with the last two headings in the list, even on a page with no heading of its own.

### Example: nesting

```
# III. RETRIEVAL                    → ["III. RETRIEVAL"]
## A. Retrieval Source              → ["III. RETRIEVAL", "A. Retrieval Source"]
## B. Indexing Optimization         → ["III. RETRIEVAL", "B. Indexing Optimization"]     (## replaces ##)
# IV. GENERATION                    → ["IV. GENERATION"]                                  (# replaces everything)
```

### Example: a page with no heading of its own

Page 10 of the survey starts mid-section. The last heading the chunker passed, on page 9, was "E. Adapter", so:

```
[63] page 10, section "Retrieval-Augmented Generation for Large Language Models: A Survey > E. Adapter"
introduces an innovative method for integrating knowledge into white-box models via directive
fine-tuning [75]. In this approach, the retriever module is directly substituted...
```

And what gets embedded is `"... > E. Adapter\n\nintroduces an innovative method..."`.

### In the code

`chunker.py`, `add_heading` (the second half; the first half is Edge case 2):

```python
# chunker.py, lines 106–111
106      kept = []
107      for existing in headings:
108          if existing.level < heading.level:
109              kept.append(existing)
110      kept.append(heading)
111      return kept
```

- **Lines 107–109:** keep only the headings at a higher level (a smaller number of `#`s).
- **Line 110:** then add the new one.

`chunker.py`, `section_path`:

```python
# chunker.py, lines 114–116
114  def section_path(headings: list[Piece]) -> str:
115      closest = headings[-MAX_SECTION_DEPTH:]
116      return " > ".join(heading.text for heading in closest)
```

- **Line 115:** only the last `MAX_SECTION_DEPTH` (2) headings (Edge case 1).
- **Line 116:** joined with `>`.

---

## Edge Cases Found and Fixed

These came from running the chunker on four very different PDFs and having the output reviewed.

### Edge case 1: a stray heading sticks to everything

**What went wrong.** In the annual report, "The Annual Gathering in Omaha" is the only `#` heading in the whole document (page 15). Nothing after it is ever level 1, so nothing replaced it. It sat at the front of the path for 780 of 821 chunks:

```
chunk 522, page 88:  The Annual Gathering in Omaha > BERKSHIRE HATHAWAY INC. > CONSOLIDATED BALANCE SHEETS
```

Every balance sheet and risk factor was embedded with "Omaha" in front, nudging hundreds of unrelated chunks towards questions about the annual meeting.

**The fix.** Keep only the 2 closest headings:

```
before:  The Annual Gathering in Omaha > BERKSHIRE HATHAWAY INC. > CONSOLIDATED BALANCE SHEETS
after:   BERKSHIRE HATHAWAY INC. and Subsidiaries: CONSOLIDATED BALANCE SHEETS
```

Chunks with "Omaha" in the path went from 780 to 27, all of them genuinely about the meeting (pages 15–21) or the auditor's sign-off ("Omaha, Nebraska: February 22, 2025").

**The cost.** A document genuinely nested three deep loses its outermost heading. The two closest are the most specific anyway.

**In the code:** `chunker.py`, lines 18–20 (the constant) and line 115.

### Edge case 2: two headings in a row replace each other

**What went wrong.** The GDPR writes each article as two headings at the same level, one after the other:

```
## Article 17
## Right to erasure ('right to be forgotten')
1. The data subject shall have the right to obtain from the controller the erasure...
```

Same level means "replace", so the path became just "Right to erasure". Headings aren't part of the chunk text, so **"Article 17" appeared nowhere**, and a question like "What does Article 17 say?" lost its exact match.

**The fix.** Two same-level headings with **no text between them** are one title, so merge them:

```
Chapter III > Article 17: Right to erasure
```

It works across pages too: a heading at the bottom of one page and its second half at the top of the next are merged. In the annual report, 76 headings were merged, like "BERKSHIRE HATHAWAY INC. and Subsidiaries: CONSOLIDATED BALANCE SHEETS".

**In the code:** `chunker.py`:

```python
# chunker.py, lines 101–104
101      if previous_was_heading and headings and headings[-1].level == heading.level:
102          merged_text = f"{headings[-1].text}: {heading.text}"
103          merged = Piece(kind="heading", text=merged_text, level=heading.level)
104          return headings[:-1] + [merged]
```

- **Line 101:** only if the previous piece was a heading, there is one, and it's at the same level.
- **Lines 102–104:** replace the last heading with the two joined by `: `.

The flag is set in `make_chunks`: `previous_was_heading = True` after a heading (line 41), and `False` as soon as any other piece arrives (line 44).

### Edge case 3: highlight tags in the text

**What went wrong.** The PDF parser writes highlighted text as `<mark>…</mark>`, which was left in more than 20 chunks of the annual report:

```
<mark>Berkshire's operating subsidiaries are managed</mark> ...
```

**The fix.** A parsing fix, not a chunking one: `cleaning.py` now removes `<mark>` along with `<u>` (`STYLE_TAGS`).

### Edge case 4: very long "sentences" and the overlap

**What went wrong.** The first overlap rule took the last sentence only if it was under 250 characters. 5% of the survey's sentences and 10% of the report's are longer, so those boundaries got no overlap at all.

**The fix.** The overlap is always the whole last sentence, up to 500 characters. Every sentence in the survey fits; in the report, 99% do. Longer "sentences" (lists and legal clauses with no full stops) are cut to their last words, starting at a whole word (Step 5).

---

## Known Limits (Not Fixed)

All of these come from the PDF parser, not the chunker. They'd need a stronger parser.

| Limit | Example | Effect |
|---|---|---|
| Same-level headings **with text between them** still replace each other | `### GEICO` … text … `### 2024 versus 2023` gives "… > 2024 versus 2023" | The path loses "GEICO" (that text happens to name GEICO itself) |
| Multi-row table headers | The report's earnings table repeats `\|\|Ye \|ar Ended December \|31,\|` but not the row with the years | Continuation chunks of financial tables lose their year labels |
| Plain-text tables don't repeat a header | Survey Table I: the header lines and the rows end up in different chunks | Rows are still whole and readable |
| Units cut off from their table | `(dollars in millions)` became a tiny chunk of its own | The table chunk doesn't say its units |
| Contents pages and dot leaders | The datasheet's pages 7–12; `. . . . . .` in financial tables | Noise chunks; wasted space |
| Sentence ends | "Fig. 2" and "e.g." end a sentence early; `."` (a closing quote) doesn't end one | Overlap is occasionally a fragment, or two sentences |
| Words split by the parser | `<mark>11.4 billi</mark> on` becomes `11.4 billi on` | One broken word |

---

## Results on Four PDFs

From the benchmark run on your machine:

| PDF | Pages kept | Chunks | Shortest / average / longest | Longest embedded | Time |
|---|---|---|---|---|---|
| RAG survey | 17 / 21 | 111 | 110 / 754 / 1,346 | 1,429 | 7.5 s |
| GDPR | 88 / 88 | 507 | 9 / 862 / 1,493 | 1,532 | 15.8 s |
| ESP32-S3 datasheet | 87 / 87 | 272 | 33 / 477 / 1,057 | 1,160 | 21.9 s |
| Berkshire annual report | 145 / 150 | 821 | 5 / 733 / 1,476 | 1,527 | 37.2 s |

- Every embedded text is at most 1,532 characters, well under BGE's 512 tokens.
- Almost all of the time is parsing. Chunking itself takes milliseconds (7 ms for the 150-page report).
- The heading fixes don't change chunk counts or sizes, only section paths: a heading still closes a chunk whether it's merged or not.

---

## Summary

| Rule | Where |
|---|---|
| Blank lines split a page into pieces; `#` lines are headings; multi-line blocks are tables | `pieces.py`, `split_into_pieces`, `is_table` |
| Pieces are packed up to 1,000 characters | `chunker.py`, lines 46–59 |
| Headings and page ends always close a chunk | `chunker.py`, lines 35–42, 61–64 |
| Long paragraphs split by sentence | `splitting.py`, `split_paragraph` |
| Long Markdown tables split by rows, header repeated | `splitting.py`, `split_table` |
| Overlap: the last whole sentence, up to 500 characters; never after a heading or around a table | `chunker.py`, `overlap_from`; `splitting.py`, `last_sentences`, `last_words` |
| Section path: headings at a lower level are replaced; only the closest 2 are kept | `chunker.py`, `add_heading`, `section_path` |
| Back-to-back same-level headings are merged | `chunker.py`, lines 101–104 |
| The section path goes in front of the text for embedding | `models.py`, `text_for_embedding` |