# Chunking Decisions: Why Each Choice Was Made

**Date:** 3 January 2026
**Phase:** Chunk, embed, store (before writing any code)

This article records the questions I asked before building the chunker, what I understood after each answer, and how the new design compares with my old DocuChat version. The point of this phase was not to copy what tutorials do, but to understand why each number and rule exists.

---

## 1. What My Old Version Did

The old `scraper.py`:

- read each page with PyMuPDF's plain `page.get_text()`
- cut the text into **500-character** chunks with **50 characters of overlap**
- looked backwards for `. `, `! `, `? `, `\n\n` or `\n` to avoid cutting mid-sentence
- chunked each page on its own
- stored everything in one `chunks` table, created by the app on startup, with an IVFFlat vector index

Reading it again, I found two bugs that meant it barely worked:

```python
chunk = text[start:end].strip()
# if chunk:
    # chunks.append(chunk)
```

The line that saves a chunk was commented out. Any page longer than 500 characters produced **zero chunks**. A leftover debug line also stopped reading after 6 pages:

```python
if len(pages) > 5:
    break
```

---

## 2. "Why 1,000 characters? I picked 500 at random."

My question: I chose 500 without a reason. This time I want to know why we pick a size.

### The trade-off

Chunk size is a balance between two ways of failing:

| Too small | Too big |
|---|---|
| An answer is split across chunks: half an explanation in one, the rest in the next | One vector has to represent several topics, so it matches none of them strongly |
| More chunks start with "It…" or "This method…" and don't say what they're about | Fewer chunks fit in the prompt, and each brings more irrelevant text to the LLM |

The "too big" side is like averaging five songs into one sound and then trying to recognise one of them.

### Three numbers that point to about 1,000

**1. The model's limit.** BGE-large reads at most **512 tokens** per chunk. Anything past that is **cut off silently**: no error, the end of the chunk is simply never embedded. English is roughly 4 characters per token; tables and numbers are closer to 3. So the hard ceiling is about 1,500–2,000 characters. A 1,000-character chunk, plus about 150 characters of overlap and about 50 of section path, stays safely under it, even for tables.

**2. How the text is written.** Measured on the cleaned RAG survey (130 paragraphs of 150+ characters):

| | Characters |
|---|---|
| Median paragraph | 454 |
| 75% of paragraphs are under | 673 |
| 90% of paragraphs are under | 891 |
| Paragraphs that fit in **500** | **57%** |
| Paragraphs that fit in **1,000** | **95%** |

At 500, 43% of paragraphs would be cut in half. At 1,000, almost every paragraph fits whole, and short ones can be packed in pairs: about one complete thought per chunk.

**3. The prompt.** The top 5 chunks at 1,000 characters each is about 1,250 tokens of context for Groq. That's cheap, fast and focused.

### What I understood

1,000 is a **reasoned starting point, not a proven best**. It's a setting (`chunk_max_chars`), so in the evaluation phase I can run my 30 questions with 500, 1,000 and 1,500 and compare Hit@5 and MRR. That turns "I picked a number" into "I measured it on my data".

---

## 3. "Do chunks always split at a paragraph or heading, even before 1,000?"

My understanding was that every paragraph and heading forces a new chunk. That was half right.

| Boundary | Forces a new chunk? |
|---|---|
| **Heading** | **Yes, always**, even if the current chunk is tiny |
| **Page break** | **Yes, always**, so every chunk has exactly one page number to cite |
| **Paragraph** | **No.** Paragraphs are **packed together** until the next one would push the chunk past 1,000 |
| **Inside a paragraph** | Only when a single paragraph is over 1,000 on its own. Then it splits at sentence ends |

A paragraph boundary is the **preferred** place to end a chunk, not a forced one.

Example page: a heading, P1 (400 chars), P2 (350), P3 (500), a second heading, P4 (1,500):

```
Chunk 1:  P1 + P2                    750 chars. Adding P3 would make 1,250: too big
Chunk 2:  [overlap] + P3             the overlap is the last sentence of P2
          -- second heading: forced split, no overlap --
Chunk 3:  P4, first sentences        up to about 1,000
Chunk 4:  [overlap] + rest of P4
```

Tables are pieces of their own: a small table stays whole in one chunk; a large Markdown table splits by rows, with its header row repeated in every part; a plain-text table (one the parser replaced) splits at line breaks.

---

## 4. "Why keep overlap? Overlap was my gotcha for keeping all the data."

The first plan dropped overlap and said the section path "does that job better". I pushed back, and I was right to: **overlap and the section path solve different problems.**

### What overlap solves: a thought cut at a chunk boundary

```
Chunk A ends:    ...HyDE [11] constructs hypothetical documents (assumed answers to the original query).
Chunk B starts:  It focuses on embedding similarity from answer to answer rather than seeking ...
```

For "What does HyDE focus on?", chunk B holds the answer but never says "HyDE": it says "It". The section path ("C. Query Optimization") doesn't mention HyDE either. If chunk B starts with chunk A's last sentence, it contains the name and the answer together.

### Why my old overlap didn't really work

It took the last **50 characters**, starting wherever that happened to land, so the overlap usually began mid-word: `"ing the retriever and gener"`. A broken half-sentence carries almost no meaning.

### The new overlap

- **Whole sentences:** the last 1–2 sentences of the previous chunk, up to about 150 characters. A setting, `chunk_overlap_sentences`.
- **Never across a heading.** A new section starts fresh, and its heading gives the context.
- **Never into or out of a table.** A sentence glued to a table row helps nothing.
- **Allowed across a page break within the same section.** That's where sentences get cut most often. The chunk still cites its own page; the overlap is only a lead-in.

Larger chunks get a larger overlap: 150 characters for 1,000-character chunks, compared with 50 for 500.

**The cost:** boundary sentences are stored and embedded twice (about 15% more text), and two neighbouring chunks can both reach the top 5 with the same sentence, using up a slot. Since it's a setting, the evaluation can measure 0, 1 and 2 sentences.

---

## 5. "I don't understand the section path."

### The idea

Think of the PDF as folders and files: **headings are folders, chunks are files.** The section path is the folder a chunk lives in.

The chunker reads the pages from top to bottom and **remembers the last heading it passed**. Every chunk is stamped with it, **even on a later page that has no heading of its own**.

### A real example

Page 10 of the survey starts in the middle of a section, with no heading near the top:

```
introduces an innovative method for integrating knowledge into white-box models via directive
fine-tuning [75]. In this approach, the retriever module is directly substituted...
```

On its own, that doesn't say what it's about. The last heading the chunker passed, on page 9, was "E. Adapter", so the chunk is stored as:

```
page:     10
section:  E. Adapter
text:     introduces an innovative method for integrating knowledge into white-box models...
```

### Where it's used

1. **Embedding:** the vector is made from `"E. Adapter\n\n" + text`, so questions about adapters match it more strongly.
2. **The prompt:** the LLM sees which section each chunk came from.
3. **Citations:** answers can say "page 10, E. Adapter", not just "page 10".

If a PDF nests heading levels (`#` chapter, `##` section), the path nests too: "III. RETRIEVAL > D. Embedding". The survey writes every heading at the same level, so there the path is just the latest heading.

### My realisation

> If a section is long and has many paragraphs, a chunk deep inside it can sound irrelevant to the section's topic, even though in context it belongs there. Storing the section heading with every chunk fixes that.

Example: "D. Embedding" becomes four chunks:

```
Chunk 1:  "In RAG, retrieval is achieved by calculating the similarity... embedding models..."   says "embedding" itself
Chunk 2:  "...sparse retrieval models can be used to provide initial search results..."
Chunk 3:  "...within highly specialized disciplines such as healthcare, legal practice..."      reads like it's about domains
Chunk 4:  "...using the results of LLM as the supervision signal... known as LSR..."
```

Read alone, chunk 3 sounds like it's about healthcare and law. With "D. Embedding" in front of it, "when should you fine-tune the embedding model?" can still find it.

### Its limits

- **It nudges, it doesn't override.** A few words of heading in front of about 1,000 characters: the vector is still mostly about the text. It helps borderline chunks rank higher; it won't make an unrelated chunk match.
- **It's only as good as the heading.** "D. Embedding" says a lot. "Introduction" or "4.2" says little.

### Overlap and section path, side by side

| | Overlap | Section path |
|---|---|---|
| Fixes | Context lost **at a chunk boundary** | Context lost **deep inside a long section** |
| Example | "It focuses on…": what is "it"? | A chunk about healthcare that's really about embeddings |
| Adds | The previous chunk's last sentence | The heading the chunk sits under |

---

## 6. "Why two tables, documents and chunks?"

The old version had one `chunks` table, with the file name copied onto every row. The new design is the same relationship as posts and comments in my Blog CMS: a one-to-many, like JPA's `@OneToMany`.

```mermaid
erDiagram
    documents ||--o{ chunks : "has many"
    documents {
        uuid id PK
        text filename
        text sha256 "unique"
        int page_count
        int chunk_count
        jsonb parse_report
        timestamptz created_at
    }
    chunks {
        bigint id PK
        uuid document_id FK "on delete cascade"
        int chunk_index
        int page_number
        text section
        text content
        vector embedding "1024 dims"
        tsvector search "generated"
    }
```

| Problem with one table | Fixed by two tables |
|---|---|
| Facts about the PDF copied onto every chunk row | Stored once, in `documents` |
| Deleting meant `DELETE … WHERE source_file = 'x.pdf'` | Delete one document row; Postgres deletes its chunks (`ON DELETE CASCADE`) |
| Two different files called `report.pdf` got mixed together | Each upload has its own id |
| The same file could be stored twice | `sha256` is `UNIQUE`, so the database refuses duplicates |
| Listing PDFs meant `SELECT DISTINCT source_file` | `SELECT * FROM documents` |

Searching within one PDF later is just `WHERE document_id = …`.

The tables come from a **migration file** (`migrations/001_documents_and_chunks.sql`), not from code that runs on startup. Like Flyway or Laravel migrations, the schema has a history, and a migration never changes once it's been applied.

---

## 7. "Why no vector index?"

### Exact search is fast enough

Without an index, Postgres compares the question's vector with **every** chunk's vector: exact search, the same as the "flat" search in my FAISS article. Even 5,000 chunks means about 5 million multiplications, which takes milliseconds. One PDF is a few hundred chunks.

An index (IVFFlat or HNSW) makes search **approximate**: it only checks the most promising part of the data. That pays off at hundreds of thousands or millions of vectors, not at hundreds.

### The old index was actively harmful

```sql
CREATE INDEX IF NOT EXISTS chunks_embedding_idx
ON chunks USING ivfflat (embedding vector_cosine_ops)
WITH (lists = 100)
```

- IVFFlat works out its 100 clusters **once, when the index is created**, from the rows already in the table. The old code created it on an **empty** table, so the clusters meant nothing.
- By default it searches only **1 of the 100 clusters** (`probes = 1`), so most chunks were never checked. Good answers could be missed silently.

### Exact search keeps the evaluation honest

When Hit@5 changes in the evaluation phase, I want to know it's because of chunking or embeddings, not because an approximate index skipped something. If speed ever matters, pgvector 0.6 supports HNSW; adding it is one migration, and the evaluation can measure what it costs in accuracy.

---

## 8. Keyword search (new for me)

### Why

Embeddings match **meaning**, but they're weak at **exact strings**: part numbers (`GPIO45`), method names (`RRR`, `HyDE`), rare words. Keyword search is the opposite: exact, with no idea of meaning.

| Question | Embeddings | Keywords |
|---|---|---|
| "How do I make retrieval more accurate?" | Good: understands the meaning | Weak: the words may not appear |
| "What is RRR?" | Weak: a rare string | Good: exact match |

Using both and merging the results is **hybrid search**.

### How Postgres does it

- **`tsvector`:** a chunk turned into its normalised words. Words like "the" and "and" are dropped, and words are reduced to their stem ("retrieving" → "retriev"), so "retrieval" also finds "retrieving".
- **A generated column:** `search` is filled automatically from section + content on every insert. No Python code.
- **GIN index:** an inverted index, like the index at the back of a book. Each word points to the rows it appears in, so keyword lookups are instant.

This phase only adds the column and index, so the data is ready. Using it, and merging keyword and vector results with Reciprocal Rank Fusion, comes in the next phase.

---

## 9. Old vs New, in One Table

| | Old DocuChat | New AskThePDF |
|---|---|---|
| Input | Plain `get_text()`, first 6 pages only | Cleaned pages from `read_pdf()`, all pages |
| Chunk size | 500 characters | About 1,000 (setting), within BGE's 512 tokens |
| Split points | Last `. ` or newline before 500 | Headings and pages always; paragraphs packed; sentences only inside long paragraphs |
| Tables | Cut anywhere | Whole if small; split by rows with the header repeated if large |
| Overlap | 50 characters, often mid-word | 1–2 whole sentences (setting); never across headings or tables |
| Context | None | Section path, stored and embedded |
| Bug | `chunks.append` commented out: zero chunks for long pages | — |
| Embedding library | sentence-transformers + PyTorch | fastembed, CPU only, same BGE-large model |
| Questions vs passages | Embedded the same way | The instruction BGE recommends goes in front of questions only |
| Schema | One table, created on startup | `documents` + `chunks`, from a migration |
| Vector index | IVFFlat on an empty table | None: exact search |
| Keyword search | — | Full-text column + GIN index |
| Duplicates | Stored twice | Caught by a unique SHA-256 |
| Ingesting | CLI command | `POST /documents` |

---

## 10. Interview Questions

1. **How did you choose your chunk size?** About 1,000 characters: under BGE's 512-token limit even with overlap and the section path, and it fits 95% of paragraphs in my test PDF, compared with 57% at 500. It's a setting, and I compared sizes in my evaluation.
2. **What happens if a chunk is longer than the embedding model's limit?** The model silently cuts it off, so the end of the chunk is never embedded. Nothing warns you.
3. **Why do you overlap chunks, and how?** So a thought cut at a boundary still has its context, like "It focuses on…". Overlap is whole sentences, never across headings or into tables, because a character-based overlap usually starts mid-word.
4. **What's the difference between overlap and storing the section heading?** Overlap fixes context lost at a boundary; the heading fixes context lost deep inside a long section.
5. **Why didn't you add a vector index?** At a few thousand vectors, exact search takes milliseconds and is always correct. Approximate indexes pay off at much larger scales, and IVFFlat built on an empty table gives poor recall.
6. **Why keyword search if you have embeddings?** Embeddings are weak at exact strings like part numbers and acronyms; keyword search is weak at meaning. Hybrid search uses both.
7. **Why two tables instead of one?** Document facts are stored once, deletes cascade, the hash catches duplicates, and files with the same name don't collide.

---

## Key Lesson

Every number in a RAG pipeline should have a reason and a way to be checked. Chunk size, overlap and the section path all started as "this is what people do". Asking why each exists showed which problem it solves, and making each one a setting means the evaluation phase can prove whether it helps.