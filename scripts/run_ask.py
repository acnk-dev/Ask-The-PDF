"""Test script: ask a question about a stored document, from the terminal.

Not part of the app. Usage, from the project root:

    python -m scripts.run_ask "What is HyDE?"
    python -m scripts.run_ask "What is HyDE?" --document <document id>

Without --document, it asks the most recently stored document.
"""

import argparse

import psycopg

from app import rag_pipeline
from app.config import settings
from app.embeddings import embeddings
from scripts.run_search import pick_document


def main() -> None:
    parser = argparse.ArgumentParser(description="Ask a question about a stored document.")
    parser.add_argument("question")
    parser.add_argument("--document", help="document id (default: the most recent one)")
    args = parser.parse_args()

    embeddings.load_model()
    with psycopg.connect(settings.database_url) as conn:
        document = pick_document(conn, args.document)
        result = rag_pipeline.ask_question(conn, document["id"], args.question)

    print(f"{document['filename']}: {args.question}\n")
    print(result["answer"])
    print("\nSources:")
    for source in result["sources"]:
        print(f"  [{source['number']}] page {source['page']}, {source['section'] or '(no section)'}")
    print(f"\nsearch {result['seconds']['search']} s, generate {result['seconds']['generate']} s")


if __name__ == "__main__":
    main()