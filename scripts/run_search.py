"""Test script: show what search finds for a question, without the LLM.

Not part of the app. Usage, from the project root:

    python -m scripts.run_search "What is HyDE?"
    python -m scripts.run_search "What is HyDE?" --mode vector
    python -m scripts.run_search "What is HyDE?" --mode vector --no-rerank
    python -m scripts.run_search "What is HyDE?" --document <document id>

Without --document, it searches the most recently stored document.
Without --mode, it uses SEARCH_MODE from .env (default "hybrid").
Without --rerank / --no-rerank, it uses RERANK from .env (default on).
"""

import argparse

import psycopg

from app import db
from app.config import settings
from app.embeddings import embeddings
from app.rag import reranker
from app.rag.search import CANDIDATES, SEARCH_MODES, search_chunks


def main() -> None:
    parser = argparse.ArgumentParser(description="Show search results for a question.")
    parser.add_argument("question")
    parser.add_argument("--document", help="document id (default: the most recent one)")
    parser.add_argument("--mode", choices=SEARCH_MODES, default=settings.search_mode)
    parser.add_argument("--rerank", action=argparse.BooleanOptionalAction, default=settings.rerank)
    args = parser.parse_args()

    embeddings.load_model()
    if args.rerank:
        reranker.load_model()
    with psycopg.connect(settings.database_url) as conn:
        document = pick_document(conn, args.document)
        results = search_chunks(conn, document["id"], args.question, args.mode, args.rerank)

    print(f"{document['filename']}: top {len(results)} for {args.question!r} ({args.mode} search{', reranked' if args.rerank else ''})")
    print(f"(ranks are out of {CANDIDATES} per search; - means not found by that search)\n")
    print(f"{'#':>2}  {'rrf':>6}  {'rerank':>6}  {'vector':>6}  {'keyword':>7}  {'page':>4}  section / text")
    for number, result in enumerate(results, start=1):
        vector = result.vector_rank or "-"
        keyword = result.keyword_rank or "-"
        rerank = "-" if result.rerank_score is None else f"{result.rerank_score:.3f}"
        print(f"{number:>2}  {result.score:6.4f}  {rerank:>6}  {vector:>6}  {keyword:>7}  {result.page_number:>4}  {result.section}")
        print(f"{'':>42}{result.content[:90]!r}")


def pick_document(conn: psycopg.Connection, document_id: str | None) -> dict:
    if document_id:
        document = db.get_document(conn, document_id)
        if document is None:
            raise SystemExit(f"No document with id {document_id}")
        return document

    documents = db.list_documents(conn)
    if not documents:
        raise SystemExit("No documents stored: run scripts.run_ingest first")
    return documents[0]  # newest first


if __name__ == "__main__":
    main()