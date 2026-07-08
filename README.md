# AskThePDF

Upload a PDF, ask questions about it, and get answers that cite the exact excerpts they
came from. A retrieval-augmented generation (RAG) app with a FastAPI backend, PostgreSQL +
pgvector, a local embedding model and reranker, and a React frontend.

![Chat with cited sources](assets/screenshots/chat.png)

## Tech Stack

| Layer | Technology |
|-------|-----------|
| API | FastAPI, Python |
| Database | PostgreSQL 16 + pgvector, psycopg 3 (connection pool) |
| PDF parsing | PyMuPDF / pymupdf4llm |
| Embeddings | `BAAI/bge-large-en-v1.5` (sentence-transformers, runs locally) |
| Reranker | `BAAI/bge-reranker-v2-m3` (sentence-transformers, runs locally) |
| LLM | `openai/gpt-oss-120b` on Groq |
| Frontend | React 19, Vite, Tailwind CSS v4, axios, lucide-react |

---

## How It Works

```
Upload:  PDF -> parse -> chunk -> embed -> store in Postgres (text + vector + keyword index)

Ask:     question -> vector + keyword search (top 20) -> rerank (top 5) -> LLM -> answer with [1]..[5] citations
```

**Parsing** (`app/pdf/`). pymupdf4llm turns each page into Markdown with its layout
(headings, paragraphs, tables). We then repair what commonly goes wrong in real PDFs:
broken tables are turned back into readable text, two-column pages are put back in
reading order, contents pages and empty pages are dropped, and the reference list is
removed. Every page keeps its page number, so answers can cite pages.

**Chunking** (`app/chunking/`). A heading or a new page always starts a new chunk;
paragraphs and tables are packed together up to 1,000 characters. A long paragraph is
split by sentences, a long table by rows (repeating its header). Each chunk starts with
the last sentence of the previous one for context, and is tagged with its section path
(e.g. `4.1 System > 4.1.3.5 Power Management Unit`).

**Embeddings** (`app/embeddings/`). Each chunk, with its section path in front, becomes a
1024-number vector with BGE-large. The model reads at most 512 tokens, and the number of
characters per token varies a lot (about 4 for prose, under 2 for pin tables), so every
chunk is measured with the model's own tokenizer and split if it is too long, instead of
being cut off silently.

**Search and reranking** (`app/rag/search.py`, `app/rag/reranker.py`).
1. *Hybrid search*: pgvector finds the 20 chunks closest in meaning to the question,
   Postgres full-text search finds the 20 best word matches, and Reciprocal Rank Fusion
   merges the two lists into 20 candidates.
2. *Reranking*: a cross-encoder reads the question and each of the 20 candidates
   **together** and scores how well that chunk answers it, which is far more precise than
   comparing two vectors. The top 5 go to the LLM.

`SEARCH_MODE` switches to `vector` or `keyword` search alone, and `RERANK=false` turns the
reranker off. Vector + rerank ranked slightly better than hybrid + rerank with the same
answer results; see [Benchmarks](#benchmarks).

**Answering** (`app/rag/answer.py`). The LLM gets the 5 excerpts, numbered, and must
answer only from them, cite them as `[1]`–`[5]`, and reply exactly
`Not in this document.` when they don't contain the answer. Citations to numbers that
don't exist are removed before the answer is returned.

**Uploads are deduplicated** by SHA-256: uploading the same file again returns the stored
document instantly.

---

## Using the App

![Upload a PDF](assets/screenshots/upload.png)

1. **Upload a PDF**: click *Upload PDF* (or press `U`), then drop a file or choose one.
   Text PDFs up to 50 MB; scanned PDFs are not supported yet. Your documents are listed
   in the sidebar with their page and chunk counts.
2. **Ask a question**: open a document and type a question. The answer shows its
   citations as numbered chips, plus how long search and generation took.
3. **Check the sources**: the *Sources* panel shows the excerpts behind the selected
   answer, cited ones first, each with its page number. `V` and `K` are the chunk's rank
   in vector and keyword search, `R` is the reranker's score from 0 to 1. Click a
   citation chip or a card to open the full excerpt; click an earlier answer to see its
   sources.
4. **Manage**: chat history is kept per document in your browser. *Clear chat* empties
   it; the trash icon deletes the document and its chunks. Light and dark themes are in
   the bottom-left corner.

---

## Benchmarks

46 questions over 3 PDFs of different kinds: a RAG survey paper (academic, made-up method
names), the GDPR (long legal text) and the ESP32-S3 datasheet (tables, numbers, pin
names). 40 have an answer with a verified page; 6 are not in the document and must be
refused.

**Search** (no LLM): is a chunk from the right page among the 5 the LLM gets?

| Setup | Hit@5 | MRR@5 | ms / question |
|---|---|---|---|
| vector | 95% | 0.801 | 27 |
| keyword | 65% | 0.429 | 2 |
| hybrid (vector + keyword, RRF) | 90% | 0.733 | 18 |
| vector + rerank | 98% | 0.902 | 244 |
| **hybrid + rerank (default)** | **98%** | **0.878** | 251 |

**Answers** (full pipeline, 40 answerable questions, graded by reading each answer):

| Setup | Correct | Partial | Wrong |
|---|---|---|---|
| vector | 33 | 4 | 3 |
| hybrid | 33 | 2 | 5 |
| vector + rerank | 37 | 3 | 0 |
| **hybrid + rerank (default)** | **37** | 3 | **0** |

All setups refused all 6 out-of-document questions.

Key findings:
- **Hybrid search was worse than vector alone.** Keyword search's generic matches
  ("rights", "clock", "pins") pushed correct chunks out of the top 5, causing wrong
  refusals on number questions.
- **Every vector miss was an ordering problem**: the right chunk was always in the top
  20, which is exactly what a reranker fixes.
- **The first reranker, `bge-reranker-base`, broke even**: it fixed 3 answers and broke 2.
  A debug script ruled out our own code and showed the model itself could not recognise
  a correct answer about an unfamiliar name ("LLMLingua"). Switching to
  `bge-reranker-v2-m3` fixed it: no wrong answers.

### Reproduce

Upload `test1.pdf`, `test2.pdf` and `test3.pdf` first (the questions are in
`scripts/benchmarking/eval_questions.json`), then:

```bash
# search, every setup with and without the reranker (no LLM, about a minute)
python -m scripts.benchmarking.run_eval

# answers for one setup (uses Groq, about 15 minutes)
python -m scripts.benchmarking.run_eval --answers --mode hybrid --rerank
```

Reports are written to `data/test-outputs/`.

---

## Setup

### Prerequisites

- Python 3.12+
- Node.js 20.19+ or 22.12+
- PostgreSQL 16 with the [pgvector](https://github.com/pgvector/pgvector) extension
- A free [Groq](https://console.groq.com) API key

### 1. Clone

```bash
git clone <repo-url> ask-the-pdf
cd ask-the-pdf
```

### 2. Database

Run this as a PostgreSQL superuser (e.g. `sudo -u postgres psql`). The app connects as
`askpdf`, which is not allowed to create the `vector` extension itself:

```sql
CREATE USER askpdf WITH PASSWORD 'your-password';
CREATE DATABASE askpdf OWNER askpdf;
\c askpdf
CREATE EXTENSION vector;
```

The app creates its tables and indexes on first start.

### 3. Backend

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

Create `.env` in the project root:

```dotenv
DATABASE_URL=postgresql://askpdf:your-password@localhost:5432/askpdf
GROQ_API_KEY=your-groq-api-key
```

Then start the API:

```bash
uvicorn app.main:app --reload
```

The API starts on **http://localhost:8000**. The first start downloads the embedding model
and the reranker (about 3.5 GB); later starts load them from the cache.

### 4. Frontend

In a second terminal:

```bash
cd frontend
npm install
```

Create `frontend/.env`:

```dotenv
VITE_API_URL=http://localhost:8000
```

Then start it:

```bash
npm run dev
```

The app opens on **http://localhost:5173**.

### Optional settings

Everything else has a working default: search mode (`vector`, `keyword` or `hybrid`),
reranking on/off and model, LLM model, GPU/CPU, upload size limit and CORS origins. See
`.env.example` in the project root for the full list with descriptions.

---

## API Overview

Base URL: `http://localhost:8000`. Interactive docs at `/docs`.
A Postman collection with every endpoint is in `assets/postman/`.

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/ping` | Liveness: the app is running |
| GET | `/health` | Readiness: database and LLM reachable (503 if not) |
| POST | `/documents` | Upload a PDF (`multipart/form-data`, field `file`) |
| GET | `/documents` | List documents, newest first |
| DELETE | `/documents/{id}` | Delete a document, its chunks and its file |
| POST | `/documents/{id}/ask` | Ask a question about a document |

Every response has the same shape:

```json
{ "status": "success", "code": 200, "message": "Answered", "data": { } }
```

**Upload**: `201` when stored, `200` when the same file was already uploaded, `400` not a
PDF, `413` too large, `422` unreadable or no text (scanned).

```bash
curl -X POST http://localhost:8000/documents -F "file=@paper.pdf"
```

**Ask**: `404` unknown document, `429` LLM rate limit reached, `502` LLM failed.

```bash
curl -X POST http://localhost:8000/documents/<id>/ask \
  -H "Content-Type: application/json" \
  -d '{"question": "What are the three paradigms of RAG?"}'
```

```json
{
  "status": "success",
  "code": 200,
  "message": "Answered",
  "data": {
    "answer": "The three paradigms are Naive RAG, Advanced RAG and Modular RAG [1][3].",
    "sources": [
      {
        "number": 1,
        "page": 4,
        "section": "Retrieval-Augmented Generation for Large Language Models: A Survey > B. Advanced RAG",
        "excerpt": "Advanced RAG introduces specific improvements to overcome...",
        "vector_rank": 1,
        "keyword_rank": null,
        "rerank_score": 0.999
      }
    ],
    "seconds": { "search": 0.25, "generate": 1.02 }
  }
}
```

---

## Project Structure

```
app/
├── api/routes.py       # all endpoints
├── pdf/                # parsing: layout, tables, columns, cleaning, page filters
├── chunking/           # chunker and splitting rules
├── embeddings/         # BGE embeddings and the token-limit split
├── rag/                # search, reranker, answer generation, citation cleanup
├── rag_pipeline.py     # upload and ask, step by step
├── db.py               # connection pool, schema, queries
├── config.py           # settings, read from .env
└── main.py             # startup, CORS, error handlers

frontend/src/
├── pages/              # Home, Upload, Chat
├── components/         # chat, upload, layout, common
├── hooks/              # useFetch, useRequest, useChatHistory, useTheme
└── utils/, config/     # API client, formatting, chat storage

scripts/
├── benchmarking/       # evaluation questions and runner
├── run_search.py       # what search finds for a question
└── debug_rerank.py     # what the reranker reads and the scores it gives
```

---

## Known Limitations

- **Text PDFs only**: scanned or image-only PDFs are rejected, and images, charts and
  figures inside a PDF are ignored.
- **Complex tables** (merged cells, footnote markers next to numbers) can come out
  imperfectly because of the parser, which can make an answer quote a wrong value.
- **One document per question**: questions can't span several PDFs.

---

## Future Scope

- **Better parsing with vision models**: Docling or a similar library that uses vision
  models to read layout, tables and images, adding support for scanned PDFs and figures.
  Parsing would then take much longer, so ingestion would move to a **background job**
  (upload returns at once, the app polls for status) to avoid HTTP timeouts.
- Open the PDF at the cited page from a source card
- HNSW index for large collections
- Give the reranker each chunk's section heading (one measured miss depends on it)