"""Test script: show exactly what the reranker reads and the score it gives.

Not part of the app. Usage, from the project root:

    python -m scripts.debug_rerank "What does LLMLingua do?" --document <document id>
    python -m scripts.debug_rerank "What does LLMLingua do?" --document <id> --mode vector --full

For every search candidate it prints the (question, chunk text) pair as sent to the
model, the score from one batched call (what the app does), the score from
scoring that pair alone, the raw logit, and how many tokens the pair has. The
batched and alone scores should be equal: if not, padding or batching is broken.

It also scores two made-up pairs first, as a sanity check of the model itself.
"""

import argparse
import math

import psycopg
import sentence_transformers

from app.config import settings
from app.embeddings import embeddings
from app.rag import reranker
from app.rag.search import CANDIDATES, SEARCH_MODES, search_chunks

SANITY_PAIRS = [
    (
        "What does LLMLingua do?",
        "LLMLingua uses a small language model to remove unimportant tokens and compress the prompt.",
    ),
    ("What does LLMLingua do?", "The capital of France is Paris."),
]


def main() -> None:
    parser = argparse.ArgumentParser(description="Print the reranker's input and scores.")
    parser.add_argument("question")
    parser.add_argument("--document", required=True, help="document id")
    parser.add_argument("--mode", choices=SEARCH_MODES, default="hybrid")
    parser.add_argument("--full", action="store_true", help="print each chunk's whole text, not the first 300 chars")
    args = parser.parse_args()

    embeddings.load_model()
    reranker.load_model()
    model = reranker.loaded_model()

    print(f"sentence-transformers {sentence_transformers.__version__}, model {settings.rerank_model}")
    print(f"max tokens {reranker.MAX_TOKENS}")
    print(f"'LLMLingua' as the model reads it: {model.tokenizer.tokenize('LLMLingua')}\n")

    print("=== Sanity check ===")
    for question, text in SANITY_PAIRS:
        score = score_alone(model, question, text)
        print(f"{score:.4f}  logit {logit(score):+7.2f}  {text!r}")

    with psycopg.connect(settings.database_url) as conn:
        # Rerank off: the candidates in search order, exactly as the reranker would get them.
        results = search_chunks(conn, args.document, args.question, args.mode, rerank=False, top_k=CANDIDATES)

    texts = []
    for result in results:
        texts.append(reranker_input(result))

    batched_scores = reranker.score_chunks(args.question, texts)

    print(f"\n=== {len(results)} candidates for {args.question!r} ({args.mode} search) ===")
    for number, result in enumerate(results, start=1):
        text = texts[number - 1]
        batched = batched_scores[number - 1]
        alone = score_alone(model, args.question, text)
        tokens = count_pair_tokens(model, args.question, text)
        cut = "  CUT OFF" if tokens > reranker.MAX_TOKENS else ""

        print(f"\n--- #{number}  page {result.page_number}  V{result.vector_rank or '-'} K{result.keyword_rank or '-'}")
        print(f"batched {batched:.4f}   alone {alone:.4f}   logit {logit(alone):+7.2f}   tokens {tokens}{cut}")
        print(f"QUERY: {args.question!r}")
        if args.full:
            print(f"DOC:   {text!r}")
        else:
            print(f"DOC:   {text[:300]!r}")


def reranker_input(result) -> str:
    """The text the app sends for this chunk. Change this to try other inputs (e.g. with the section)."""
    return result.content


def score_alone(model, question: str, text: str) -> float:
    """One pair on its own: no other pairs in the batch, so no padding."""
    return float(model.predict([(question, text)])[0])


def count_pair_tokens(model, question: str, text: str) -> int:
    """Tokens in question + text as the model reads them, before any cutting off."""
    return len(model.tokenizer(question, text)["input_ids"])


def logit(score: float) -> float:
    """The model's raw output before the 0-1 squashing: 0.99 is about +4.6, 0.5 is 0."""
    score = min(max(score, 1e-7), 1 - 1e-7)
    return math.log(score / (1 - score))


if __name__ == "__main__":
    main()