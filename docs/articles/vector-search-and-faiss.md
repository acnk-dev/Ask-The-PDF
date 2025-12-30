# Vector Search, Cosine Similarity and FAISS

**Date:** 11 December 2026
**Context:** Written just before starting the ingestion pipeline for AskThePDF, after asking how my old DocuChat found chunks, and what FAISS is.

---

## How This Started

The questions, in the order I asked them:

> My old DocuChat used cosine similarity to find chunks in the vector DB, right?

> I read something about FAISS. What is it? A library full of different search mechanisms for vectors? Can I use it with my vector DB?

> Without some DB, what does FAISS even run its search on?

> So it's on-the-fly computing? Not meant for long-term memory RAG?

> Realistically, every chunk gets loaded into RAM from disk anyway. What's the charm?

> Why is it efficient to keep all 500k vectors in RAM, instead of a DB loading only the few chunks the LLM needs? Who even does that?

The short answers: "yes", "yes, and it replaces part of the DB rather than working with it", "plain numbers in RAM", "no, it can be saved to disk", "how little work it does, not where the data is", and "high-throughput search systems". This article is the longer version.

---

## 1. What my old DocuChat actually did

DocuChat stored chunk embeddings in Postgres with pgvector and searched with the `<=>` operator, which returns **cosine distance**. It also had an `ivfflat` index on the vector column.

That index was part of why search was unreliable: it was created on an **empty table**. An IVF index groups vectors into clusters when it's built, and with no data there were no meaningful clusters, so later searches could skip the clusters holding the best matches. pgvector's own advice is to build this kind of index after the data is loaded.

AskThePDF uses **no vector index at all**: with a few hundred chunks per PDF, comparing against every vector is instant and never misses.

---

## 2. Cosine similarity, from first principles

An embedding is a list of numbers (1,024 of them for `bge-large-en-v1.5`). Think of it as an arrow pointing somewhere in a 1,024-dimensional space. Texts with similar meaning point in similar directions.

**Cosine similarity measures the angle between two arrows, ignoring their length:**

```
cosine_similarity(a, b) = (a · b) / (|a| × |b|)
```

| Angle between arrows | Cosine similarity | Meaning |
|---|---|---|
| 0° (same direction) | 1 | Very similar meaning |
| 90° (perpendicular) | 0 | Unrelated |
| 180° (opposite) | -1 | Opposite (rare for text embeddings) |

A tiny 2D example:

```
a = (1, 0)      b = (0.8, 0.6)      c = (0, 1)

a · b = 0.8     →  similarity(a, b) = 0.8   (close)
a · c = 0       →  similarity(a, c) = 0     (unrelated)
```

### Normalized vectors make it just a dot product

If every vector is scaled to length 1 (**normalized**), the bottom of the formula is `1 × 1`, so:

```
cosine_similarity(a, b) = a · b
```

That's why cosine search is so cheap: it's one multiply-and-add per dimension. BGE embeddings are typically used normalized.

### Similarity vs distance

pgvector's `<=>` returns **distance**, not similarity:

```
cosine_distance = 1 - cosine_similarity
```

So **smaller is closer**, and queries use `ORDER BY embedding <=> query_vector LIMIT 20`.

pgvector has three distance operators:

| Operator | Measures | Smaller means |
|---|---|---|
| `<->` | Euclidean (L2) distance | Closer |
| `<#>` | Negative inner product | More similar (it's negated so `ORDER BY` ascending still works) |
| `<=>` | Cosine distance | More similar |

For normalized vectors, all three give the same ranking.

---

## 3. Exact search vs approximate search

**Exact (flat) search:** compare the question's vector with every stored vector and keep the best. It never misses.

I measured it on a small 2-core machine: one question against **100,000 vectors of 1,024 numbers took 36 ms**. For one PDF with a few hundred chunks, it's effectively free.

**Approximate search (ANN, "approximate nearest neighbour"):** at millions or billions of vectors, comparing against everything gets too slow, so an index narrows down where to look. It's much faster, but it can occasionally miss a true best match. The fraction of true matches it finds is called **recall**.

| | Exact search | Approximate search |
|---|---|---|
| Speed | Grows with the number of vectors | Much faster at large scale |
| Misses matches? | Never | Sometimes (tunable) |
| Needs an index? | No | Yes, built and maintained |
| Right for | Thousands to maybe a few hundred thousand vectors | Millions and more |

---

## 4. The main index types

These ideas appear in every vector search tool, FAISS, pgvector, Chroma and the rest.

### Flat

No index: compare against everything. Exact. This is what AskThePDF does.

### IVF (inverted file index)

1. At build time, split all vectors into clusters (for example, 1,000 clusters), each with a centre point.
2. At search time, find the few clusters whose centres are closest to the question (for example, the nearest 10), and only compare against vectors in those clusters.

```mermaid
flowchart LR
    Q[Question vector] --> C[Find nearest cluster centres]
    C --> S1[Search cluster 12]
    C --> S2[Search cluster 47]
    C --> S3[Search cluster 803]
    S1 --> R[Best matches]
    S2 --> R
    S3 --> R
```

This is the **cluster index**. FAISS calls it IVF, short for "inverted file", the same idea as the index at the back of a book, where each entry points to where things are.

Settings: how many clusters to make, and how many to search per question. Searching more clusters gives better recall but is slower. **Weak spot:** bad clusters mean missed matches, which is exactly what happened to DocuChat's `ivfflat` index built on an empty table.

### HNSW (hierarchical navigable small world)

A layered graph where each vector is linked to some of its neighbours. The top layers have few vectors and long jumps; the bottom layer has all of them. A search starts at the top, hops toward the question, then drops a layer and repeats, like zooming in on a map.

It's fast and accurate, needs no training step, and copes with new data being added. It's the most common choice today, and pgvector has supported it since version 0.5. The trade-off is more memory and slower index building.

### PQ (product quantization)

This is **compression**. Compresses each vector into a short code, so billions of vectors fit in memory. It's lossy, so accuracy drops a little. It's often combined with IVF (IVF + PQ).

| Index | Exact? | Speed at scale | Memory | Typical use |
|---|---|---|---|---|
| Flat | Yes | Slow | Full vectors | Small collections, ground truth for testing |
| IVF | No | Fast | Full vectors | Large collections, data loaded before indexing |
| HNSW | No | Very fast | More than full vectors | Default choice for most apps |
| PQ / IVF+PQ | No | Fast | Much less | Huge collections, tight memory |

---

## 5. So what is FAISS?

**FAISS (Facebook AI Similarity Search)** is an open-source library from Meta's AI research team for storing vectors and finding the nearest ones fast. It's written in C++, has Python bindings, and runs on CPU or GPU. It implements all of the index types above, and many combinations of them.

**The key point: FAISS is a library, not a database.** It does nearest-neighbour search and nothing else:

- no tables, no columns for chunk text or page numbers
- no SQL, no filtering by document
- no keyword search
- no server; it lives in memory inside your Python process
- saving and loading the index file is your job

### The best analogy

| Plain text search | Vector search |
|---|---|
| **Lucene:** a search library | **FAISS:** a vector search library |
| **Elasticsearch / OpenSearch:** a full search server built on Lucene, with storage, APIs and filtering | **A vector database:** storage, metadata, filtering and APIs, with search algorithms inside |

A vector database contains something FAISS-like on the inside. Some engines let you choose FAISS as their vector engine; OpenSearch's k-NN feature offers it as one option. pgvector implements its own versions of these algorithms (IVFFlat and HNSW) inside Postgres.

**One line:** FAISS is the search engine part without the database part. A vector DB is the search engine part *plus* the database part.

---

## 6. Without a database, what does FAISS search?

**Plain numbers in RAM.** A search algorithm doesn't need a database, only the vectors loaded in memory. I ran this to see exactly what FAISS works on:

```
the data FAISS gets is just a matrix in RAM:
 [[0.45 0.53 0.7  0.2 ]      <- chunk 0's embedding (real ones have 1,024 numbers)
  [0.78 0.37 0.5  0.02]      <- chunk 1
  [0.58 0.59 0.2  0.52]      <- chunk 2
  [0.07 0.3  0.57 0.76]      <- chunk 3
  [0.31 0.32 0.78 0.44]]     <- chunk 4

index.add(vectors)           -> FAISS copies these numbers into its own memory
index.search(question, 3)    -> nearest rows: [2 0 1]   scores: [1.0  0.82  0.787]
write_index(...)             -> saved to a plain file: 125 bytes
read_index(...)              -> reloaded, 5 vectors
```

1. My embedding model turns every chunk into a row of numbers. Together, that's a big grid: one row per chunk, one column per dimension.
2. `index.add()` hands the grid to FAISS. It keeps it in RAM, arranged however its algorithm needs: as-is for flat search, grouped for the cluster index, linked as a graph for HNSW.
3. A search is arithmetic on that RAM. It returns **row numbers and scores**, nothing else: no text, no page numbers.
4. If the program stops, the RAM is gone, unless I saved it with `write_index()`.

How much RAM: each number is 4 bytes, so a 1,024-number vector is 4 KB.

| Collection | Vectors | RAM for the vectors |
|---|---|---|
| AskThePDF, one PDF | ~300 | ~1.2 MB |
| A large company knowledge base | 100,000 | ~410 MB |
| A web-scale system | 100 million | ~410 GB |

Postgres does the same arithmetic in RAM during a search. The difference is that its vectors *live* on disk in tables next to the text, and Postgres loads them for me. With FAISS, I load them, keep them in memory and connect the row numbers back to my chunks.

---

## 7. Is FAISS only for short-term, on-the-fly search?

No. The expensive part, embedding every chunk, still happens **once, at upload**, exactly as with pgvector. FAISS just keeps the finished vectors in RAM while the app runs.

Long-term memory with FAISS:

```
upload:   embed chunks -> index.add(vectors) -> write_index("pdfs.faiss")   + save chunk text somewhere
startup:  read_index("pdfs.faiss") -> back in RAM, ready to search
question: search in RAM -> row numbers -> look up chunk text
```

The index file *is* the long-term memory. Many RAG tutorials and frameworks do exactly this: save the index to a folder, load it next time. What I'd take on myself: saving after every change, keeping the text in sync with the rows, deleting a PDF's rows, and coordinating several processes.

| | Keeps vectors in | Survives restart | Who manages it |
|---|---|---|---|
| FAISS | RAM while running, a file when saved | Yes, if I save and reload | Me |
| pgvector | Disk tables, loaded as needed | Always | The database |

---

## 8. What's the charm? Same RAM, very different amounts of work

My objection: everything gets loaded into RAM eventually, so what's special? I measured 500,000 vectors (256 numbers each, all already in RAM) searched four ways on a small 2-core machine:

| Method | Time per question | Accuracy | Memory |
|---|---|---|---|
| Plain Python loop, comparing one by one | ~4.7 s | Exact | — |
| FAISS flat (exact) | 2.2 ms | Exact | 512 MB |
| FAISS cluster index (search 8 of 1,024 clusters) | 0.21 ms | 100% of the true top 10 here | 512 MB |
| FAISS cluster index + compression | 0.08 ms | Only 17% of the true top 10 | ~16 MB |

Same data, same RAM in every row. The difference is **how the CPU walks through it.**

### The phone-book analogy

A huge phone book is already open on my desk (in RAM), and I need the 10 people most like a description.

- **Python loop:** read every entry aloud, one at a time, doing the maths in my head. Correct, painfully slow.
- **FAISS flat:** the same full scan, by a machine that reads dozens of entries in one glance. It multiplies many numbers per CPU instruction and works in big batches that suit the CPU's cache. Still every entry, about **2,000x faster**, just by doing the arithmetic well.
- **Cluster index:** the phone book is organised into neighbourhoods. Open only the 8 neighbourhoods closest to the description and skip the other 1,016. **10x faster again**, and here it still found the exact top 10.
- **Compression:** swap the book for a pocket version where every entry is squeezed into a short code. **32x less memory**, so billions of entries fit in RAM, but entries get blurry: here it picked the wrong people most of the time. In practice it's tuned, or the shortlist is re-checked against the full vectors.

**The charm is speed and scale on the same hardware:** carefully optimised arithmetic, algorithms that skip most of the data, compression that fits more into RAM, and GPU support on top.

Why not just Postgres? Postgres is a general-purpose warehouse: rows on disk pages, transactions, many users, every data type. Vectors are one of many things it manages. FAISS is a specialist that does only this, keeping vectors as one tight block of numbers that suits the CPU.

---

## 9. "But a DB only loads the few chunks the LLM needs"

This was my biggest confusion. Two different things get loaded:

| | What it is | How much is needed |
|---|---|---|
| **The vectors** | The numbers used to *decide* which chunks match | All of them, or a large part, compared against the question |
| **The chunk text** | What gets sent to the LLM | Only the top 5 |

A database **can't** load "only a few chunks" until it has compared the question against the vectors to find out *which* few. Finding the top 5 means reading vectors and doing arithmetic, in RAM, exactly like FAISS:

```
Database:  question -> read vectors (from its memory cache, or disk) -> compare -> top 5 ids -> load 5 texts -> LLM
FAISS:     question -> vectors already in RAM                        -> compare -> top 5 ids -> load 5 texts -> LLM
```

Only the text of the top 5 ever goes to the LLM, in both cases. The difference is **where the vectors sit while they're compared**. And databases already keep frequently used data in a RAM cache to avoid disk on every query; serious vector databases keep their search indexes in RAM too.

### The library analogy

I ask a librarian: "Find me the 5 books most like this one."

- **Catalogue cards** = vectors. Each card summarises one book.
- **Books** = chunk text. I read only 5, and that's what the LLM gets.

To pick the 5, the librarian **must look through the cards**; there's no knowing which 5 are closest without comparing.

- **Database:** cards in drawers, pulled out to compare, with the most-used drawers kept open on the desk.
- **FAISS:** every card permanently spread out on a huge desk, arranged for fast scanning.

Either way, only 5 books leave the shelf.

---

## 10. Who actually needs FAISS over a database?

**High-throughput systems**, where thousands of questions arrive every second and fetching vectors from disk each time is unaffordable:

| System | Why vectors must stay in RAM |
|---|---|
| **Recommendations** ("people who liked this also liked...") | Millions of products or videos, a lookup on every page view |
| **Image and video search** (find visually similar pictures) | Billions of items, results expected instantly |
| **Large company search and RAG** | Millions of documents, many users asking at once |
| **Duplicate detection** ("is this new item one we already have?") | Every new upload checked against everything stored |
| **Ad and content matching** | Matching users or queries to items in real time |

These systems look like this:

```mermaid
flowchart LR
    U[Thousands of questions per second] --> S1[Search server 1: index part 1 in RAM]
    U --> S2[Search server 2: index part 2 in RAM]
    U --> S3[Search server 3: index part 3 in RAM]
    S1 --> M[Merge top results]
    S2 --> M
    S3 --> M
    M --> T[Text store: fetch content by id]
    B[Background jobs] -. rebuild and update indexes .-> S1
    B -.-> S2
    B -.-> S3
```

- **Search servers** hold vector indexes in RAM all the time.
- **The collection is split across machines** when it's too big for one.
- **Background jobs** rebuild or update the indexes as data changes.
- **Text lives in a separate store**, fetched by id once the top results are known.

FAISS-style libraries are the engine inside those search servers.

---

## 11. The Redis comparison

The way it finally clicked: **FAISS is to vector search roughly what Redis is to key-value lookups.** Not a perfect match, but the same spirit:

| | Redis | FAISS |
|---|---|---|
| Keeps data in | RAM | RAM |
| Why | Disk is too slow for very frequent lookups | Disk is too slow for very frequent similarity searches |
| Persistence | Optional snapshots to disk | Optional index files on disk |
| Specialises in | Fast key lookups and simple data structures | Fast nearest-neighbour search: optimised arithmetic, cluster indexes, compression, GPUs |
| Usually sits next to | A main database (Postgres, MySQL) holding the full records | A text or document store holding the content |

### FAISS alone is like Redis as your only database

Using FAISS as the *only* store for a RAG app is a lot like using Redis as your *only* database:

| | Redis as the only DB | FAISS as the only vector store |
|---|---|---|
| Speed | Very fast, everything in RAM | Very fast, everything in RAM |
| Survives restarts | Only via snapshots I configure | Only via index files I save |
| Richer queries | Limited: no joins, no SQL-style filtering | Limited: no filtering by document, no keyword search |
| Relationships between data | Modelled by hand | Row-to-chunk mapping kept by hand |
| Size limit | My RAM | My RAM (compression stretches it) |
| Works fine when | Data is small and simple, and speed matters most | Vectors are few, or speed and scale matter most |

The usual setups line up the same way:

| Traditional apps | Vector search |
|---|---|
| **Postgres alone:** fine for most apps | **pgvector alone:** fine for most RAG apps (AskThePDF) |
| **Redis in front of Postgres:** when traffic gets heavy | **FAISS-style search servers next to a text store:** when traffic and scale get heavy |
| **Redis as the only DB:** possible, with trade-offs I manage myself | **FAISS as the only store:** possible (many RAG tutorials do it), with the same kind of trade-offs |

People do run Redis as their main database, with persistence on, for simple and speed-critical data. And plenty of small RAG projects run on a saved FAISS index plus a JSON file of chunks. Both work; I'd just be taking on the bookkeeping a real database does for me.

**One line:** pgvector is Postgres doing it all; FAISS is the Redis-style specialist added when speed and scale demand it.

One refinement to my own wording: FAISS doesn't keep a "cache" of only the relevant vectors. It holds **the whole collection** (split across machines if needed), because any vector could be the best match for the next question. And being in RAM is only half the charm; the other half is the specialised algorithms that do far less work per question.

---

## 12. "Can I use FAISS with my vector DB?"

Not really alongside it; it would replace the DB's vector search. If AskThePDF used FAISS, the architecture would look like this:

```mermaid
flowchart LR
    Q[Question] --> E[Embed question]
    E --> F[FAISS index in memory]
    F --> R[Row numbers 3, 17, 42]
    R --> M[My own row-to-chunk-id list]
    M --> P[Postgres: SELECT chunks WHERE id IN ...]
    P --> A[Chunks with text and page numbers]
```

```python
import faiss

# upload: build the index (in memory)
index = faiss.IndexFlatIP(1024)        # exact search, inner product = cosine for normalized vectors
index.add(chunk_vectors)               # rows 0, 1, 2... in the order added
chunk_ids = [...]                      # I keep this myself: FAISS row -> chunk id in Postgres

# question: nearest 5 rows, then look the chunks up in Postgres
scores, rows = index.search(question_vector.reshape(1, -1), 5)
ids = [chunk_ids[r] for r in rows[0]]
# SELECT ... FROM chunks WHERE id = ANY(%s)
```

The glue I'd have to write and maintain myself:

- the row-to-chunk mapping
- saving the index to a file and reloading it when the app restarts
- rebuilding it when a PDF is deleted
- filtering to one document (FAISS searches everything it holds)
- combining with keyword search (FAISS has none)

With pgvector, all of that is one SQL query:

```sql
SELECT id, page_number, content
FROM chunks
WHERE document_id = %s
ORDER BY embedding <=> %s
LIMIT 20;
```

---

## 13. Comparing the options

| | FAISS | pgvector (AskThePDF) | ChromaDB (my Copilot memory at BrowserStack) |
|---|---|---|---|
| What it is | Search library in my process | Postgres extension | Small vector database |
| Storage | In memory; I save and load files | Postgres tables on disk | Saves to disk itself |
| Chunk text, page numbers | Kept elsewhere by me | Normal columns next to the vector | Stored as metadata |
| Filtering | Not really | Plain SQL `WHERE` | Basic metadata filters |
| Keyword search in the same query | No | Yes, Postgres full-text search | No |
| Transactions, updates, deletes | Awkward | Full Postgres | Basic |
| GPU | Yes | No | No |
| Shines at | Huge collections, raw speed, research | Apps that already have a database | Quick prototypes and small apps |

---

## 14. When I'd actually reach for FAISS

- tens of millions of vectors or more
- GPU-accelerated search
- tight memory, using compression (PQ)
- experiments comparing index types and their recall
- offline batch jobs: deduplication, clustering, finding near-duplicate documents

**Why AskThePDF stays on pgvector:** one PDF is a few hundred chunks, exact search takes milliseconds, and I need filtering by document and keyword search in the same database for hybrid search in phase 5.

---

## My Final Understanding

1. **Cosine similarity** compares the direction of two embeddings; with normalized vectors it's a cheap dot product.
2. **Every vector search compares the question against stored vectors in RAM**, whether it's FAISS, pgvector or anything else. Only the top results' text goes to the LLM.
3. **FAISS is a library, not a database:** the search engine part without storage, metadata, filtering or keyword search.
4. **Its charm is doing far less work on the same RAM:** optimised arithmetic, cluster indexes that skip most of the data, compression that fits more into memory, and GPUs.
5. **It's built for high-throughput, very large systems**, where indexes stay in RAM across many servers, like Redis for similarity search.
6. **For AskThePDF, pgvector is the right choice:** a few hundred vectors, exact search in milliseconds, and filtering plus keyword search in the same database.

---

## Interview Questions I Can Now Answer

**Q: What is cosine similarity, and why is it common for embeddings?**
It measures the angle between two vectors, ignoring their length, so it compares direction (meaning) rather than magnitude. With normalized vectors it's just a dot product, which is very cheap.

**Q: What's the difference between exact and approximate nearest-neighbour search?**
Exact compares against every vector and never misses, but gets slow at scale. Approximate uses an index (IVF, HNSW) to search only part of the data: much faster, with a small chance of missing true matches, measured as recall.

**Q: IVF vs HNSW?**
IVF clusters vectors and searches only the nearest clusters; it needs representative data before building and can miss matches when clusters are poor. HNSW navigates a layered neighbour graph; it's fast and accurate and handles new data well, but uses more memory and builds more slowly.

**Q: What's FAISS, and would you use it instead of a vector database?**
A library of vector index and search algorithms, without storage, metadata, filtering or keyword search. I'd use it at very large scale or for GPU search or research. For an app that already has a database, pgvector gives the same core algorithms plus SQL, filtering and transactions in one place.

**Q: If a database only sends the top 5 chunks to the LLM, why keep all vectors in RAM?**
Because finding the top 5 means comparing the question against the vectors first. Only the text of the winners goes to the LLM, but the comparison touches all vectors, or a large part via an index. At high traffic, reading them from disk for every question is too slow, so search services keep indexes in RAM.

**Q: Why did your first RAG project's search miss results?**
Its IVF index was built on an empty table, so the clusters were meaningless and searches skipped the right ones. The fix for a small collection is exact search, or building the index after the data is loaded.