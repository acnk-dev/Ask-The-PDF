"""Hybrid search: find the chunks that best answer a question.

Two searches, each good where the other is weak:
    vector search   matches meaning ("make retrieval more accurate")
    keyword search  matches exact words ("HyDE", "GPIO45")

Their result lists are merged with Reciprocal Rank Fusion: each chunk scores
1 / (60 + its rank) in every list it appears in. A chunk ranked high in both
lists wins; one found by only one search can still make the top results.
"""

from dataclasses import dataclass

import psycopg

from app import db
from app.embeddings import embeddings

CANDIDATES = 20  # how many results each search contributes before merging
TOP_K = 5  # how many chunks go to the LLM
# RRF's constant: a bigger number flattens the gap between rank 1 and rank 10.
# 60 is the value from the paper that introduced RRF, and the usual default.
RRF_K = 60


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


def hybrid_search(conn: psycopg.Connection, document_id: str, question: str) -> list[SearchResult]:
    """The TOP_K chunks of a document that best match the question, best first."""
    query_vector = embeddings.embed_query(question)
    vector_rows = db.vector_search(conn, document_id, query_vector, CANDIDATES)
    keyword_rows = db.keyword_search(conn, document_id, question, CANDIDATES)
    return reciprocal_rank_fusion(vector_rows, keyword_rows)[:TOP_K]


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