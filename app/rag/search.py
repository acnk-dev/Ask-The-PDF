"""Search: find the chunks that best answer a question.

Two searches, each good where the other is weak:
    vector search   matches meaning ("make retrieval more accurate")
    keyword search  matches exact words ("HyDE", "GPIO45")

The mode picks which ones run:
    "vector"   vector search only (plain RAG)
    "keyword"  keyword search only
    "hybrid"   both, merged with Reciprocal Rank Fusion

RRF: each chunk scores 1 / (60 + its rank) in every list it appears in. A chunk
ranked high in both lists wins; one found by only one search can still make the
top results. With one list, RRF keeps that list's order, so every mode goes
through the same code.

Reranking (optional, on top of any mode): the top CANDIDATES after merging are
scored by a cross-encoder (see reranker.py) and sorted by that score instead.
"""

from dataclasses import dataclass

import psycopg

from app import db
from app.embeddings import embeddings
from app.rag import reranker

CANDIDATES = 20  # how many results each search contributes, and how many get reranked
TOP_K = 5  # how many chunks go to the LLM
# RRF's constant: a bigger number flattens the gap between rank 1 and rank 10.
# 60 is the value from the paper that introduced RRF, and the usual default.
RRF_K = 60

SEARCH_MODES = ("vector", "keyword", "hybrid")


@dataclass
class SearchResult:
    """A chunk found for a question, with where it ranked in each search."""

    chunk_id: int
    chunk_index: int
    page_number: int
    section: str
    content: str
    vector_rank: int | None = None  # 1 = closest in meaning; None = not in the vector results
    keyword_rank: int | None = None  # 1 = best keyword match; None = no shared words
    score: float = 0.0  # the fused RRF score
    rerank_score: float | None = None  # 0 to 1 from the reranker; None = not reranked


def search_chunks(
    conn: psycopg.Connection, document_id: str, question: str, mode: str, rerank: bool, top_k: int = TOP_K
) -> list[SearchResult]:
    """The top_k chunks of a document that best match the question, best first.

    The app always uses TOP_K (what the LLM gets); the evaluation script asks for
    more, to see whether a missed chunk was at least among the candidates.
    """
    if mode not in SEARCH_MODES:
        raise ValueError(f"Unknown search mode {mode!r}, expected one of {SEARCH_MODES}")

    vector_rows = []
    keyword_rows = []
    if mode in ("vector", "hybrid"):
        query_vector = embeddings.embed_query(question)
        vector_rows = db.vector_search(conn, document_id, query_vector, CANDIDATES)
    if mode in ("keyword", "hybrid"):
        keyword_rows = db.keyword_search(conn, document_id, question, CANDIDATES)

    candidates = reciprocal_rank_fusion(vector_rows, keyword_rows)[:CANDIDATES]
    if rerank:
        candidates = rerank_results(question, candidates)
    return candidates[:top_k]


def rerank_results(question: str, results: list[SearchResult]) -> list[SearchResult]:
    """The same results, sorted by the reranker's score, best first."""
    chunk_texts = []
    for result in results:
        chunk_texts.append(result.content)

    scores = reranker.score_chunks(question, chunk_texts)
    for result, score in zip(results, scores):
        result.rerank_score = score

    return sorted(results, key=lambda result: result.rerank_score, reverse=True)


def reciprocal_rank_fusion(vector_rows: list[dict], keyword_rows: list[dict]) -> list[SearchResult]:
    """Merge two ranked lists of chunks into one, best first."""
    results: dict[int, SearchResult] = {}  # chunk id -> its result

    for rank, row in enumerate(vector_rows, start=1):
        result = result_for(results, row)
        result.vector_rank = rank
        result.score += 1 / (RRF_K + rank)

    for rank, row in enumerate(keyword_rows, start=1):
        result = result_for(results, row)
        result.keyword_rank = rank
        result.score += 1 / (RRF_K + rank)

    return sorted(results.values(), key=lambda result: result.score, reverse=True)


def result_for(results: dict[int, SearchResult], row: dict) -> SearchResult:
    """The result for this row's chunk, created the first time the chunk is seen."""
    if row["id"] not in results:
        results[row["id"]] = SearchResult(
            chunk_id=row["id"],
            chunk_index=row["chunk_index"],
            page_number=row["page_number"],
            section=row["section"],
            content=row["content"],
        )
    return results[row["id"]]