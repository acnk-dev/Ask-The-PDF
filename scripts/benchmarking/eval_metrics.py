"""Helpers for scripts/benchmarking/run_eval.py: scoring search results and answers.

Not part of the app.

A search "hits" when a chunk from one of the question's expected pages is found.
Pages, not chunk ids, because re-ingesting a PDF changes the ids but not the pages.

    Hit@5   the expected page is in the top 5: the excerpts the LLM actually gets
    Hit@20  the expected page is somewhere in the top 20 candidates: a reranker
            could still move it up. In the top 20 but not the top 5 = an
            ordering problem; not even in the top 20 = a search problem.
    MRR@5   1 / rank of the first hit, 0 if it isn't in the top 5. Rewards
            putting the answer first, not just somewhere in the five.
"""

import re

from app.rag.answer import NOT_FOUND
from app.rag.search import SearchResult

CITATION = re.compile(r"\[(\d+)\]")
ERROR_PREFIX = "(ERROR)"  # run_eval puts this in front of an answer that failed (rate limit, Groq down)


def first_hit_rank(results: list[SearchResult], expected_pages: list[int]) -> int | None:
    """Rank (from 1) of the first result on an expected page, or None if there is none."""
    for rank, result in enumerate(results, start=1):
        if result.page_number in expected_pages:
            return rank
    return None


def reciprocal_rank(rank: int | None, cutoff: int) -> float:
    """1 / rank when the hit is within the cutoff, else 0."""
    if rank is None or rank > cutoff:
        return 0.0
    return 1 / rank


def is_refusal(answer: str) -> bool:
    """Did the LLM give the fixed "not in this document" reply?"""
    return answer.strip().startswith(NOT_FOUND)


def cited_pages(answer: str, results: list[SearchResult]) -> list[int]:
    """The pages of the excerpts the answer cites: [2] means results[1]."""
    pages = []
    for match in CITATION.findall(answer):
        number = int(match)
        if 1 <= number <= len(results):
            page = results[number - 1].page_number
            if page not in pages:
                pages.append(page)
    return pages


def answer_verdict(question_type: str, answer: str, cited: list[int], expected_pages: list[int]) -> str:
    """What can be checked automatically. Whether the wording is right is for a person to read."""
    if answer.startswith(ERROR_PREFIX):
        return "error"
    refused = is_refusal(answer)
    if question_type == "not_in_document":
        return "correct refusal" if refused else "answered, should have refused"
    if refused:
        return "wrongly refused"
    for page in cited:
        if page in expected_pages:
            return "cites an expected page"
    return "cites other pages only"