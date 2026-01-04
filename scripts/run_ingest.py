"""Test script: parse, chunk, embed and store one PDF in Postgres.

Not part of the app. Usage, from the project root:

    python -m scripts.run_ingest data/test1.pdf
    python -m scripts.run_ingest data/test1.pdf --replace    # delete the stored copy first

The tables are created automatically if they don't exist yet.
"""

import argparse
import hashlib
import time
from pathlib import Path

import psycopg

from app import db
from app.chunking.chunker import make_chunks
from app.config import settings
from app.embeddings import embeddings
from app.pdf.reader import read_pdf


def main() -> None:
    parser = argparse.ArgumentParser(description="Parse, chunk, embed and store a PDF.")
    parser.add_argument("pdf", help="path to the PDF, e.g. data/test1.pdf")
    parser.add_argument("--replace", action="store_true", help="delete the stored copy first")
    args = parser.parse_args()

    pdf_path = Path(args.pdf)
    if not pdf_path.is_file():
        raise SystemExit(f"No such file: {pdf_path}")
    sha256 = hashlib.sha256(pdf_path.read_bytes()).hexdigest()

    # The `with` block commits when it ends normally, and rolls back on an error.
    with psycopg.connect(settings.database_url) as conn:
        db.create_tables(conn)
        existing = db.find_document_by_hash(conn, sha256)
        if existing and not args.replace:
            print(f"Already stored as {existing['id']} ({existing['chunk_count']} chunks). Use --replace.")
            return
        if existing:
            db.delete_document(conn, existing["id"])
            print(f"Deleted the stored copy {existing['id']}")

        seconds = {}

        started = time.perf_counter()
        pages, report = read_pdf(str(pdf_path))
        seconds["parse"] = time.perf_counter() - started

        started = time.perf_counter()
        chunks = make_chunks(pages, settings.chunk_max_chars, settings.chunk_overlap_sentences)
        seconds["chunk"] = time.perf_counter() - started
        if not chunks:
            raise SystemExit("No text found: scanned or image-only PDFs are not supported")

        started = time.perf_counter()
        embeddings.load_model()
        seconds["load model"] = time.perf_counter() - started

        started = time.perf_counter()
        chunk_count_before = len(chunks)
        chunks, vectors = embeddings.embed_chunks(chunks)  # splits chunks over the token limit
        seconds["embed"] = time.perf_counter() - started

        started = time.perf_counter()
        document = db.insert_document(conn, pdf_path.name, sha256, report, chunks, vectors)
        seconds["store"] = time.perf_counter() - started

    print(f"Stored {pdf_path.name} as {document['id']}")
    print(f"  {report.total_pages} pages -> {len(pages)} kept -> {chunk_count_before} chunks", end="")
    print(f" -> {len(chunks)} after fitting the token limit")
    for step, value in seconds.items():
        print(f"  {step:<11} {value:6.2f} s")


if __name__ == "__main__":
    main()