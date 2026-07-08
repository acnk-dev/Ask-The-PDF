"""The app's two jobs, step by step: storing a PDF, and answering a question about it.

    ingest_pdf:    hash -> already stored? -> save file -> parse -> chunk -> embed -> store
    ask_question:  document exists? -> search (+ rerank) -> generate answer -> sources
"""

import hashlib
import time
from pathlib import Path

import psycopg
import pymupdf
from psycopg.errors import UniqueViolation

from app import db
from app.chunking.chunker import make_chunks
from app.config import settings
from app.embeddings import embeddings
from app.pdf.reader import read_pdf
from app.rag.answer import generate_answer
from app.rag.search import search_chunks

EXCERPT_CHARS = 300  # how much of each source chunk to return with an answer


class UnreadablePdfError(Exception):
    """The file starts like a PDF but PyMuPDF cannot open it."""


class NoTextError(Exception):
    """The PDF has no text we can read: scanned pages or images only."""


class DocumentNotFoundError(Exception):
    """No stored document has this id."""


def ingest_pdf(conn: psycopg.Connection, filename: str, content: bytes) -> tuple[dict, bool, dict]:
    """Store a PDF and its chunks.

    Returns the document, whether it is new (False: the same file was already
    stored), and how many seconds each step took.
    """
    sha256 = hashlib.sha256(content).hexdigest()
    existing = db.find_document_by_hash(conn, sha256)
    if existing is not None:
        return existing, False, {}

    path = upload_path(sha256)
    path.write_bytes(content)
    try:
        document, seconds = parse_and_store(conn, filename, sha256, path)
    except UniqueViolation:
        # The same file was uploaded twice at once, and the other request stored it first.
        return db.find_document_by_hash(conn, sha256), False, {}
    except Exception:
        path.unlink(missing_ok=True)  # no saved file without a stored document
        raise
    return document, True, seconds


def parse_and_store(conn: psycopg.Connection, filename: str, sha256: str, path: Path) -> tuple[dict, dict]:
    """Parse, chunk, embed and store a saved PDF: the document, and seconds per step."""
    seconds = {}

    started = time.perf_counter()
    try:
        pages, report = read_pdf(str(path))
    except pymupdf.FileDataError as error:
        raise UnreadablePdfError("The PDF could not be opened") from error
    seconds["parse"] = seconds_since(started)

    started = time.perf_counter()
    chunks = make_chunks(pages, settings.chunk_max_chars, settings.chunk_overlap_sentences)
    seconds["chunk"] = seconds_since(started)
    if not chunks:
        raise NoTextError("No text found in the PDF: scanned or image-only PDFs are not supported")

    started = time.perf_counter()
    chunks, vectors = embeddings.embed_chunks(chunks)  # splits chunks over the token limit
    seconds["embed"] = seconds_since(started)

    started = time.perf_counter()
    document = db.insert_document(conn, filename, sha256, report, chunks, vectors)
    seconds["store"] = seconds_since(started)

    return document, seconds


def ask_question(conn: psycopg.Connection, document_id: str, question: str) -> dict:
    """Answer a question from one document: the answer, its numbered sources, and timings."""
    if db.get_document(conn, document_id) is None:
        raise DocumentNotFoundError(document_id)
    seconds = {}

    started = time.perf_counter()
    results = search_chunks(conn, document_id, question, settings.search_mode, settings.rerank)
    seconds["search"] = seconds_since(started)

    started = time.perf_counter()
    answer = generate_answer(question, results)
    seconds["generate"] = seconds_since(started)

    # Source [1] is results[0]: the same numbers the answer cites.
    sources = []
    for number, result in enumerate(results, start=1):
        sources.append(
            {
                "number": number,
                "page": result.page_number,
                "section": result.section,
                "excerpt": result.content[:EXCERPT_CHARS],
                "vector_rank": result.vector_rank,
                "keyword_rank": result.keyword_rank,
                "rerank_score": result.rerank_score,
            }
        )
    return {"answer": answer, "sources": sources, "seconds": seconds}


def delete_document(conn: psycopg.Connection, document_id: str) -> bool:
    """Delete a document, its chunks and its saved file. False if not found."""
    sha256 = db.delete_document(conn, document_id)
    if sha256 is None:
        return False
    upload_path(sha256).unlink(missing_ok=True)
    return True


def upload_path(sha256: str) -> Path:
    """Uploads are named by their hash, so the same file always has the same name."""
    folder = Path(settings.upload_dir)
    folder.mkdir(parents=True, exist_ok=True)
    return folder / f"{sha256}.pdf"


def seconds_since(started: float) -> float:
    return round(time.perf_counter() - started, 2)