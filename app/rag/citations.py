"""Cleaning up the citations in an LLM answer before it is returned."""

import re

# gpt-oss sometimes cites in its own built-in style, 【2†L1-L4】 or 【2】.
NATIVE_CITATION = re.compile(r"【(\d+)(?:†[^】]*)?】")
CITATION = re.compile(r"\[(\d+)\]")
# A space left before punctuation after removing a citation: "protection [16]." -> "protection ."
SPACE_BEFORE_PUNCTUATION = re.compile(r"[ \t]+([.,;:!?])")


def clean_citations(answer: str, source_count: int) -> str:
    """Turn native citations into [n], then drop any [n] that isn't one of the excerpts."""
    answer = NATIVE_CITATION.sub(r"[\1]", answer)
    return remove_invalid_citations(answer, source_count)


def remove_invalid_citations(answer: str, source_count: int) -> str:
    """Remove citations outside 1..source_count.

    Documents have their own numbering, like GDPR's recitals "(15)", "(16)", and
    the LLM sometimes copies those as [15][16] though there are only 5 excerpts.
    "...national security [2][15][16]."  ->  "...national security [2]."
    """
    parts = []
    last_end = 0
    for match in CITATION.finditer(answer):
        parts.append(answer[last_end:match.start()])
        number = int(match.group(1))
        if 1 <= number <= source_count:
            parts.append(match.group(0))
        last_end = match.end()
    parts.append(answer[last_end:])
    return SPACE_BEFORE_PUNCTUATION.sub(r"\1", "".join(parts))