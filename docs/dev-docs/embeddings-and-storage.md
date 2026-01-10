# Embeddings and Storage, Explained With Examples

**Date:** 10 January 2026

How chunks become vectors and end up in Postgres: the model, the database tables, the ingest test script, the problem we found with the model's token limit, and how it was fixed. Each section says what happens, shows an example, then the code with line numbers.

Line numbers match `app/embeddings/embeddings.py`, `app/embeddings/token_limit.py` and `app/db.py`.

---

## Overview

```mermaid
flowchart TD
    A["PDF"] --> B["read_pdf(): cleaned pages"]
    B --> C["make_chunks(): chunks of ~1,000 characters"]
    C --> D["embed_chunks(): count tokens, split anything over 512"]
    D --> E["BGE-large: one 1,024-number vector per chunk"]
    E --> F["insert_document(): documents row + chunks rows, one transaction"]
    F --> G[("Postgres: embedding column for meaning, search column for keywords")]
```

`scripts/run_ingest.py`, a test script, runs these steps from the terminal. The app runs the same steps in `app/rag_pipeline.py`.

---

## Part 1: The Model

### What an embedding is

An embedding model turns text into a list of numbers (a vector) such that texts with similar **meaning** get similar vectors. BGE-large gives 1,024 numbers per text. Chunk 0 of the survey starts:

```
[0.0011283588, 0.01806996, -0.0031359943, -0.014084524, -0.019900441, -0.03707178, ...]   (1,024 numbers)
```

No single number means anything. Meaning only shows when you compare two whole vectors.

### The choices

| Choice | Decision | Why |
|---|---|---|
| Model | `BAAI/bge-large-en-v1.5` | Strong English retrieval model; 1,024 dimensions; same as the old DocuChat |
| Library | sentence-transformers (PyTorch) | Same as the old version, and flexible with models. fastembed (ONNX, CPU only) was considered: smaller, and enough for this, but we kept the familiar library |
| Device | GPU if available, else CPU (`embedding_device` setting) | Inference is a short burst: 111 chunks in 1.24 s, about 1.3 GB of VRAM. It's not training. `EMBEDDING_DEVICE=cpu` keeps the GPU out of it |
| Vector length | Normalised to 1 | Every vector has length 1, so comparing two is just their dot product, which is the cosine similarity |
| Questions | Prefixed with BGE's search instruction | BGE recommends it for questions, not passages |

### Loading once

The model is loaded once and kept in a module-level variable, the same pattern as the connection pool: a singleton, like a Spring bean created at startup.

```python
# embeddings.py, lines 19–26
19  model: SentenceTransformer | None = None
20  
21  
22  def load_model() -> None:
23      """Load the model; the first time, this downloads it (about 1.3 GB)."""
24      global model
25      # device=None lets sentence-transformers pick: the GPU if there is one, else the CPU.
26      model = SentenceTransformer(settings.embedding_model, device=settings.embedding_device)
```

- **Line 19:** empty until loaded.
- **Line 24:** `global` lets the function assign the module-level variable instead of creating a local one.
- **Line 26:** the first time, this downloads the model (1.34 GB) to `~/.cache/huggingface/hub/`, which survives reboots. After that it loads from disk in seconds.

```python
# embeddings.py, lines 58–61
58  def loaded_model() -> SentenceTransformer:
59      if model is None:
60          raise RuntimeError("Embedding model not loaded: call load_model() at startup")
61      return model
```

Every function that needs the model goes through `loaded_model()`, so forgetting to load it gives a clear error instead of `'NoneType' object has no attribute 'encode'`.

### Passages and questions

```python
# embeddings.py, lines 41–50
41  def embed_passages(texts: list[str]) -> list[list[float]]:
42      """One vector per text, for storing chunks."""
43      vectors = loaded_model().encode(texts, batch_size=BATCH_SIZE, normalize_embeddings=True)
44      return vectors.tolist()
45  
46  
47  def embed_query(question: str) -> list[float]:
48      """The vector for a question, with BGE's search instruction in front."""
49      vector = loaded_model().encode(QUERY_INSTRUCTION + question, normalize_embeddings=True)
50      return vector.tolist()
```

- **Line 43:** `encode` takes a list of texts and returns all their vectors, processing 16 at a time (`BATCH_SIZE`, line 17). `normalize_embeddings=True` makes each vector length 1.
- **Line 44:** `encode` returns a NumPy array; `.tolist()` turns it into plain Python lists for the database.
- **Line 49:** a question gets BGE's instruction in front of it (line 15): `"Represent this sentence for searching relevant passages: What is HyDE?"`. Passages are embedded as they are.

What gets embedded for a chunk is `chunk.text_for_embedding`: the section path, a blank line, then the text (see `chunking-pipeline.md`, Step 6).

### Checking it works

`scripts/run_search.py` embeds a question and shows the chunks found for a stored document, with each one's rank in the vector and keyword searches:

```bash
python -m scripts.run_search "What is HyDE?"
```

In the database, a chunk's own vector can also act as the "question":

```sql
WITH target AS (
    SELECT embedding FROM chunks
    WHERE content ILIKE '%HyDE [11] construct hypothetical documents%' LIMIT 1
)
SELECT c.chunk_index, c.page_number,
       round((1 - (c.embedding <=> t.embedding))::numeric, 3) AS similarity,
       left(c.content, 90)
FROM chunks c, target t
ORDER BY c.embedding <=> t.embedding
LIMIT 6;
```

`<=>` is pgvector's cosine distance (0 = same direction), so `1 - distance` is the similarity. The nearest chunks should be about query transformation and rewriting.

---

## Part 2: The Database

### Two tables

```python
# db.py, lines 60–92
60  SCHEMA = """
61  CREATE EXTENSION IF NOT EXISTS vector;
62  
63  CREATE TABLE IF NOT EXISTS documents (
64      id           UUID PRIMARY KEY DEFAULT gen_random_uuid(),
65      filename     TEXT NOT NULL,
66      sha256       TEXT NOT NULL UNIQUE,          -- the same file is stored once
67      page_count   INTEGER NOT NULL,              -- pages in the PDF
68      chunk_count  INTEGER NOT NULL,
69      parse_report JSONB NOT NULL,                -- what the PDF pipeline fixed or skipped
70      created_at   TIMESTAMPTZ NOT NULL DEFAULT now()
71  );
72  
73  CREATE TABLE IF NOT EXISTS chunks (
74      id           BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
75      document_id  UUID NOT NULL REFERENCES documents (id) ON DELETE CASCADE,
76      chunk_index  INTEGER NOT NULL,              -- position in the document, from 0
77      page_number  INTEGER NOT NULL,
78      section      TEXT NOT NULL DEFAULT '',      -- e.g. 'III. RETRIEVAL > D. Embedding'
79      content      TEXT NOT NULL,
80      embedding    VECTOR(1024) NOT NULL,         -- BGE-large, from section + content
81      -- Keyword search: Postgres fills this in on every insert.
82      search       TSVECTOR GENERATED ALWAYS AS (to_tsvector('english', section || ' ' || content)) STORED,
83  
84      UNIQUE (document_id, chunk_index)           -- also serves as the index for "chunks of a document"
85  );
86  
87  -- An inverted index for keyword search: word -> rows that contain it.
88  CREATE INDEX IF NOT EXISTS chunks_search_idx ON chunks USING GIN (search);
89  
90  -- No vector index on purpose: exact search over a few thousand chunks takes
91  -- milliseconds and is always correct. See docs/dev-docs/chunking-decisions.md.
92  """
```

- **`documents`** (lines 63–71): one row per PDF. `sha256` is `UNIQUE`, so the same file can't be stored twice. `parse_report` keeps what the PDF pipeline fixed or skipped, as JSON.
- **`chunks`** (lines 73–85): one row per chunk, linked to its document. `ON DELETE CASCADE` (line 75) means deleting a document deletes its chunks.
- **`embedding VECTOR(1024)`** (line 80): pgvector's column type.
- **`search`** (line 82): a **generated column**. Postgres computes it from section + content on every insert, turning the text into normalised words for keyword search. Our code never writes it.
- **`UNIQUE (document_id, chunk_index)`** (line 84): no duplicate positions, and it doubles as the index for "all chunks of this document".
- **GIN index** (line 88): an inverted index for keyword search, word → rows.
- **No vector index** (lines 90–91): exact search over a few thousand vectors takes milliseconds and is always correct. The old DocuChat built an IVFFlat index on an empty table, which gives poor results.

```python
# db.py, lines 95–97
95  def create_tables(conn: psycopg.Connection) -> None:
96      """Create the tables if they don't exist yet; does nothing if they do."""
97      conn.execute(SCHEMA)
```

`IF NOT EXISTS` everywhere means this is safe to run every time. It runs at app startup (`main.py`) and at the start of `run_ingest.py`, so there's nothing to run by hand.

**The trade-off we accepted:** `IF NOT EXISTS` can't change a table that already exists. Adding a column later would need an `ALTER TABLE`. Migration files (like Laravel's or Flyway's) handle that, but the schema isn't expected to change once the rewrite is done, so one `db.py` is simpler.

### Storing a document

```python
# db.py, lines 112–153
112  def insert_document(
113      conn: psycopg.Connection,
114      filename: str,
115      sha256: str,
116      report: ParseReport,
117      chunks: list[Chunk],
118      vectors: list[list[float]],
119  ) -> dict:
120      """Save a document with all its chunks, all or nothing."""
121      with conn.transaction():  # if any insert fails, none of them are kept
122          with conn.cursor(row_factory=dict_row) as cur:
123              cur.execute(
124                  f"""
125                  INSERT INTO documents (filename, sha256, page_count, chunk_count, parse_report)
126                  VALUES (%s, %s, %s, %s, %s)
127                  RETURNING {DOCUMENT_COLUMNS}
128                  """,
129                  (filename, sha256, report.total_pages, len(chunks), Jsonb(asdict(report))),
130              )
131              document = cur.fetchone()
132  
133              rows = []
134              for chunk, vector in zip(chunks, vectors):
135                  rows.append(
136                      (
137                          document["id"],
138                          chunk.index,
139                          chunk.page_number,
140                          chunk.section,
141                          chunk.text,
142                          to_vector_literal(vector),
143                      )
144                  )
145              # One statement, many rows: psycopg sends them together, not one round trip each.
146              cur.executemany(
147                  """
148                  INSERT INTO chunks (document_id, chunk_index, page_number, section, content, embedding)
149                  VALUES (%s, %s, %s, %s, %s, %s::vector)
150                  """,
151                  rows,
152              )
153      return document
```

- **Line 121:** `conn.transaction()`, like `@Transactional`: if any insert fails, none are kept. You never get a document with half its chunks.
- **Lines 123–131:** insert the document. `RETURNING` hands back the new row, including the `id` Postgres generated, which the chunks need. `Jsonb(asdict(report))` turns the report dataclass into a dict and sends it as JSONB.
- **Lines 133–144:** one tuple per chunk. `zip(chunks, vectors)` pairs chunk 0 with vector 0, and so on.
- **Lines 146–152:** `executemany`, like JDBC's batch insert: one statement for every row, sent together. The 821-chunk annual report is stored in under a second.

`%s` placeholders are like `?` in a `PreparedStatement`: values are sent separately from the SQL, so text from a PDF can never run as SQL.

```python
# db.py, lines 228–230
228  def to_vector_literal(vector: list[float]) -> str:
229      """pgvector's text format, '[0.1,0.2,...]', so no extra driver package is needed."""
230      return "[" + ",".join(str(value) for value in vector) + "]"
```

The driver doesn't know pgvector's type, so the vector is sent as text in pgvector's format and cast with `%s::vector` (line 149).

### Finding and deleting

```python
# db.py, lines 106–109
106  def find_document_by_hash(conn: psycopg.Connection, sha256: str) -> dict | None:
107      with conn.cursor(row_factory=dict_row) as cur:
108          cur.execute(f"SELECT {DOCUMENT_COLUMNS} FROM documents WHERE sha256 = %s", (sha256,))
109          return cur.fetchone()
```

```python
# db.py, lines 168–176
168  def delete_document(conn: psycopg.Connection, document_id: str) -> str | None:
169      """Delete a document; its chunks go with it (ON DELETE CASCADE).
170  
171      Returns the deleted file's hash (its upload is named after it), or None if not found.
172      """
173      with conn.cursor() as cur:
174          cur.execute("DELETE FROM documents WHERE id = %s RETURNING sha256", (document_id,))
175          row = cur.fetchone()
176      return row[0] if row else None
```

- `row_factory=dict_row` returns rows as dicts (`row["id"]`) instead of tuples.
- `RETURNING sha256` hands back the deleted row's hash, so the caller can remove the saved upload. No row means there was no such document.

---

## Part 3: The Ingest Test Script

```bash
python -m scripts.run_ingest data/test1.pdf             # store it
python -m scripts.run_ingest data/test1.pdf             # "Already stored ... Use --replace."
python -m scripts.run_ingest data/test1.pdf --replace   # delete the stored copy, store again
```

The steps: hash the file → already stored? → parse → chunk → load the model → embed (with the token check) → store. It prints the time for each step.

### Real timings (survey, 21 pages, RTX 5070 Ti)

| Step | First run | Why |
|---|---|---|
| parse | 7.27 s | The layout model reads every page |
| chunk | 0.00 s | String work only |
| load model | 89.48 s | **Downloading** 1.34 GB, once; seconds afterwards |
| embed | **1.24 s** | 111 chunks on the GPU |
| store | 0.12 s | One transaction, one batch |

Parsing is now the slowest step, not embedding.

`--replace` is useful whenever the chunker changes: delete and store again in one command.

### Checking in Beekeeper

```sql
SELECT count(*), min(chunk_index), max(chunk_index), count(DISTINCT page_number) FROM chunks;
-- 111 | 0 | 110 | 17

SELECT chunk_index, vector_dims(embedding), round(vector_norm(embedding)::numeric, 4) FROM chunks LIMIT 5;
-- 1024 dimensions, length 1.0000

SELECT chunk_index, page_number, left(content, 100)
FROM chunks WHERE search @@ to_tsquery('english', 'hyde');
-- the 4 chunks that mention HyDE
```

---

## Part 4: Keyword Search (Stored Now, Used Next Phase)

The `search` column turns text into normalised words:

```sql
to_tsvector('english', 'Retrieving relevant documents improves the retrieval of answers')
→ 'answer':8 'document':3 'improv':4 'relev':2 'retriev':1,6
```

- Stop words ("the", "of") are dropped.
- Words are reduced to their stem: "Retrieving" and "retrieval" both become `retriev`.
- Positions are kept, for ranking.

A question becomes the same kind of words, and `@@` finds the chunks that contain them. Questions use **OR**: requiring every word (`queri & rewrit & work`) found 0 chunks, while any word, ranked by `ts_rank_cd`, put the query-rewriting chunks on page 9 first. With the GIN index, a lookup takes 0.09 ms.

Next phase, every question runs both searches, vector (meaning) and keyword (exact words), and merges them with Reciprocal Rank Fusion.

---

## Part 5: The Problem We Found: Chunks Too Long for the Model

### What went wrong

BGE reads at most **512 tokens**. Anything longer is **cut off silently**: no error, the end of the chunk is never embedded. The chunk is still stored whole, and keyword search sees all of it, but its vector only represents the start. Rows at the bottom of a cut-off table can't be found by meaning.

The chunker counts **characters**. We estimated about 4 characters per token for prose and 3 for tables, so 1,000 + 500 of overlap + the section path looked safe. Counting real tokens found **13 of 1,711 chunks over the limit**, up to 774 tokens:

| PDF | Chunks | Over 512 | Worst |
|---|---|---|---|
| RAG survey | 111 | 1 | 563 tokens (2.3 chars/token) |
| GDPR | 507 | 0 | — |
| ESP32-S3 datasheet | 272 | 5 | 774 tokens (1.3 chars/token) |
| Berkshire annual report | 821 | 7 | 755 tokens (1.3 chars/token) |

### Why: how BGE counts tokens

BGE uses BERT's tokenizer: about 30,000 word pieces. Common words are one token each. Anything unusual is broken up, and **every punctuation mark is a token of its own**:

```
"retrieval improves the answers"   →  retrieval | improves | the | answers                    4 tokens, ~7 chars each
"$ 88,995 | $ 96,223 |"            →  $ | 88 | , | 99 | ##5 | | | $ | 96 | , | 223 | |     ~12 tokens for 21 chars
"GPIO45 U0RXD"                     →  gp | ##io | ##45 | u | ##0 | ##r | ##x | ##d           ~8 tokens for 12 chars
```

All 13 chunks were tables, or text full of table syntax:

| Chunks | What they are | Where the tokens went |
|---|---|---|
| Datasheet IO MUX pin table | `\|\|\|\|\|\|\|IO MUX Function \|\|\|\|\|\|` | Every `\|` of the empty cells, the `\|---\|---\|` line, pin names in fragments |
| Annual report's contents page | `Business Description K-1 ..........` | Every `.` of the dot leaders |
| Financial and RF tables | `$ 88,995`, `8%`, `(22,759)` | Numbers in pieces; `$`, `,`, `%`, `(` each a token |
| Survey page 13 | A paragraph, then Table II | `[26], [30], [34], …`: about 4 tokens per citation |

At 1.3 characters per token, 512 tokens is only about 670 characters.

### The two ways to fix it

1. **Clean the text more:** remove dot leaders, compress empty table cells. That fixes these 13, but only the causes we've seen, and it ties the fix to how today's parser writes tables.
2. **Check tokens at embedding time:** count real tokens with the model's own tokenizer and split anything too long. It doesn't care **why** a chunk is long.

We chose option 2. It keeps working when the parser or chunker change, and even with a different embedding model, because the limit comes from the model itself (`max_seq_length`).

One detail matters: a split chunk becomes **separate stored chunks**, each with its own text and vector. Embedding the parts and averaging their vectors back into one row would blur the vector, and the stored text wouldn't match what was embedded. So the embedding step returns the final chunk list together with the vectors.

### In the code

`embeddings.py`, `embed_chunks`:

```python
# embeddings.py, lines 29–38
29  def embed_chunks(chunks: list[Chunk]) -> tuple[list[Chunk], list[list[float]]]:
30      """Embed chunks, first splitting any that are longer than the model can read.
31  
32      Returns the chunks that were actually embedded (some may have been split,
33      and all are numbered again) and one vector for each.
34      """
35      model = loaded_model()
36      fitted = fit_to_token_limit(chunks, model.tokenizer, model.max_seq_length)
37      vectors = embed_passages([chunk.text_for_embedding for chunk in fitted])
38      return fitted, vectors
```

- **Line 36:** fit the chunks to the model's own limit, measured with its own tokenizer.
- **Line 37:** embed what came out.
- **Line 38:** return both, because the caller has to store the chunks that were actually embedded.

`token_limit.py`:

```python
# token_limit.py, lines 23–33
23  def fit_to_token_limit(chunks: list[Chunk], tokenizer, max_tokens: int) -> list[Chunk]:
24      """Split every chunk whose embedded text is over max_tokens; number them all again."""
25      fitted = []
26      for chunk in chunks:
27          for text in split_to_fit_tokens(chunk, tokenizer, max_tokens):
28              fitted.append(replace(chunk, text=text))
29  
30      renumbered = []
31      for index, chunk in enumerate(fitted):
32          renumbered.append(replace(chunk, index=index))
33      return renumbered
```

- **Lines 26–28:** each chunk becomes one or more chunks. `replace` copies the chunk with new text, keeping its page and section.
- **Lines 30–32:** number them all again, so indexes stay consecutive (0, 1, 2…) after splits.

```python
# token_limit.py, lines 36–58
36  def split_to_fit_tokens(chunk: Chunk, tokenizer, max_tokens: int) -> list[str]:
37      """The chunk's text, split into parts that each fit in max_tokens (with the section)."""
38      tokens = count_tokens(tokenizer, chunk.text_for_embedding)
39      if tokens <= max_tokens:
40          return [chunk.text]
41  
42      # Turn the token limit into a character budget, using this chunk's own
43      # characters per token (1.3 for a pin table, 4 for prose).
44      chars_per_token = len(chunk.text_for_embedding) / tokens
45      budget = int(max_tokens * chars_per_token * SAFETY_MARGIN) - len(chunk.section) - 2
46  
47      if "\n" in chunk.text:
48          parts = split_table(chunk.text, budget)  # by lines; a Markdown table repeats its header
49      else:
50          parts = split_paragraph(chunk.text, budget)  # by sentences
51      if len(parts) == 1:
52          parts = split_in_half(chunk.text)  # one line or sentence too long to split further
53  
54      # A part can still be too long if its text is denser than the chunk's average.
55      result = []
56      for part in parts:
57          result.extend(split_to_fit_tokens(replace(chunk, text=part), tokenizer, max_tokens))
58      return result
```

- **Lines 38–40:** count tokens; if it fits, keep the chunk exactly as it is.
- **Lines 44–45:** turn the token limit into a character budget, using **this chunk's own** characters per token. For the pin table at 1.3: 512 × 1.3 × 0.9 ≈ 600 characters, minus the section path. The 0.9 (`SAFETY_MARGIN`) leaves room for parts that are denser than average.
- **Lines 47–50:** reuse the chunker's splitters. Text with line breaks splits by lines, and a Markdown table repeats its header row and `|---|` line in every part. Prose splits by sentences.
- **Lines 51–52:** if the splitter couldn't split (one single line longer than the budget), cut it in half at a space.
- **Lines 55–57:** check every part again, since a part can still be over the limit. This repeats until every part fits.

```python
# token_limit.py, lines 61–63
61  def count_tokens(tokenizer, text: str) -> int:
62      """Tokens the model would read, including the 2 it adds at the start and end."""
63      return len(tokenizer(text)["input_ids"])
```

The tokenizer returns the token ids, including the 2 special tokens the model adds at the start and end. The model's 512 includes those 2.

The tokenizer is passed in as an argument rather than imported, so `token_limit.py` doesn't import `embeddings.py`, which imports `token_limit.py`. That would be a circular import.

### Example: the annual report's contents page

Before, one chunk of 755 tokens. After, four chunks, each starting with the table's header:

```
[74] 447 tokens | |Item 1.|Business Description K-1 ....  /  |---|---|  /  rows...
[75] 436 tokens | |Item 1.|Business Description K-1 ....  /  |---|---|  /  rows...
[76] 440 tokens | |Item 1.|Business Description K-1 ....  /  |---|---|  /  rows...
[77] 200 tokens | |Item 1.|Business Description K-1 ....  /  |---|---|  /  rows...
```

(Counted with a stand-in tokenizer while building; the real check is below.)

### Results, with the real tokenizer

From `scripts/check_tokens.py`:

| PDF | Before | Over 512 | After | Over 512 |
|---|---|---|---|---|
| RAG survey | 111 | 1 | 112 | **0** |
| GDPR | 507 | 0 | 507 | **0** |
| ESP32-S3 datasheet | 272 | 5 | 277 | **0** |
| Berkshire annual report | 821 | 7 | 828 | **0** |

Every chunk that was under the limit is kept unchanged; only the 13 long ones were split.

The `[transformers] Token indices sequence length is longer than ... (563 > 512)` warning in that output comes from **counting** the long chunk, not from embedding it. It's expected the first time a long text is tokenised.

---

## Old vs New

| | Old DocuChat | New AskThePDF |
|---|---|---|
| Model | BGE-large | Same |
| Library | sentence-transformers | Same |
| Loaded | When the pipeline object is created | Once, as a module-level singleton |
| Vectors normalised | No | Yes: length 1, so dot product = cosine |
| Questions | Embedded like passages | BGE's search instruction in front |
| Text embedded | Chunk text | Section path + chunk text |
| Token limit | Never checked | Counted with the model's tokenizer; long chunks split |
| Tables | One `chunks` table | `documents` + `chunks`, cascade delete |
| Inserting | One `INSERT` and one commit per chunk, and the `INSERT` had **6 columns but 5 placeholders**, so it always failed | One transaction, one batch |
| Vector index | IVFFlat on an empty table | None: exact search |
| Keyword search | — | Generated `tsvector` column + GIN index |
| Duplicates | Stored twice | Caught by a unique SHA-256 |

---

## Known Limits

| Limit | Effect |
|---|---|
| `IF NOT EXISTS` can't change existing tables | A new column would need a manual `ALTER TABLE` |
| A split chunk loses its overlap between parts | The parts of a split table don't share a lead-in sentence; the repeated header gives the context instead |
| The first model download is 1.34 GB | 90 seconds once; cached afterwards. `HF_HUB_OFFLINE=1` skips the update check |
| Uploads are synchronous | A 150-page PDF takes about 40 s, almost all parsing. Fine for scripts; the API will need to handle it later |

---

## Interview Questions

1. **What's the token limit of your embedding model, and what happens past it?** 512 tokens for BGE-large. The rest is cut off silently, so the end of the chunk isn't represented in its vector.
2. **Why did characters-per-token turn out to be unreliable?** BERT's tokenizer makes every punctuation mark a token and splits numbers and codes into pieces. Prose is about 4 characters per token; my pin tables were 1.3.
3. **How did you fix it, and why that way?** Counting real tokens with the model's own tokenizer at embedding time, and splitting any chunk over the limit into separate stored chunks. It doesn't depend on why a chunk is long, so it survives parser and model changes.
4. **Why normalise the vectors?** With length-1 vectors, cosine similarity is just the dot product, and every vector is comparable.
5. **Why no vector index?** At a few thousand chunks, exact search takes milliseconds and is always correct. Approximate indexes pay off at much larger scales.
6. **How do you make sure a document is stored completely or not at all?** One transaction around the document insert and the batch insert of its chunks.

---

## Key Lesson

An estimate that's fine for the average case can fail at the edges. Characters per token was right for prose and wrong by a factor of 3 for tables. Measuring with the real tool (the model's own tokenizer) replaced the estimate with a guarantee, and putting the check at the model, not in the cleaning, made it independent of everything upstream.