"""Split text that is too long for one chunk, and pick overlap sentences."""

import re

from app.chunking.models import Piece

# A sentence ends with . ! or ? followed by whitespace. Abbreviations such as
# "e.g. " or "Fig. 2" also match and split a sentence early; harmless for chunking.
SENTENCE_END = re.compile(r"(?<=[.!?])\s+")
# The longest overlap carried into the next chunk. Real sentences are shorter:
# in the RAG survey every sentence is at most 451 characters. A longer
# "sentence" (a list or legal clause with no full stops) is cut to its last
# words, so chunk + overlap stays under BGE's 512-token limit.
OVERLAP_MAX_CHARS = 500


def split_to_fit(piece: Piece, max_chars: int) -> list[str]:
    """The piece's text, split into parts of at most max_chars if it is longer."""
    if len(piece.text) <= max_chars:
        return [piece.text]
    if piece.kind == "table":
        return split_table(piece.text, max_chars)
    return split_paragraph(piece.text, max_chars)


def split_paragraph(text: str, max_chars: int) -> list[str]:
    """Group whole sentences into parts; a sentence longer than max_chars is cut at spaces."""
    units = []
    for sentence in split_sentences(text):
        if len(sentence) <= max_chars:
            units.append(sentence)
        else:
            units.extend(pack(sentence.split(" "), max_chars, separator=" "))
    return pack(units, max_chars, separator=" ")


def split_table(text: str, max_chars: int) -> list[str]:
    """Group rows into parts. A Markdown table repeats its header in every part."""
    lines = text.splitlines()

    is_markdown = len(lines) > 2 and lines[0].startswith("|") and set(lines[1]) <= set("|-: ")
    if not is_markdown:
        # Plain-text tables and code: no header to repeat, just keep lines whole.
        return pack(lines, max_chars, separator="\n")

    header = lines[0] + "\n" + lines[1]  # the header row and the |---|---| line under it
    room_for_rows = max_chars - len(header) - 1
    parts = []
    for rows in pack(lines[2:], room_for_rows, separator="\n"):
        parts.append(header + "\n" + rows)
    return parts


def pack(units: list[str], max_chars: int, separator: str) -> list[str]:
    """Join units in order into as few parts as possible, each at most max_chars.

    A single unit longer than max_chars becomes a part of its own.
    """
    parts = []
    current = ""
    for unit in units:
        if not current:
            current = unit
        elif len(current) + len(separator) + len(unit) <= max_chars:
            current += separator + unit
        else:
            parts.append(current)
            current = unit
    if current:
        parts.append(current)
    return parts


def split_sentences(text: str) -> list[str]:
    sentences = []
    for sentence in SENTENCE_END.split(text.strip()):
        if sentence:
            sentences.append(sentence)
    return sentences


def last_sentences(text: str, count: int) -> str:
    """The overlap: the last `count` whole sentences that fit in OVERLAP_MAX_CHARS.

    If even the last sentence is too long, its last words are used instead.
    """
    sentences = split_sentences(text)
    if not sentences or count == 0:
        return ""

    last = sentences[-1]
    if len(last) > OVERLAP_MAX_CHARS:
        return last_words(last, OVERLAP_MAX_CHARS)

    picked = [last]
    for sentence in reversed(sentences[:-1]):
        if len(picked) == count:
            break
        if len(" ".join([sentence] + picked)) > OVERLAP_MAX_CHARS:
            break
        picked.insert(0, sentence)
    return " ".join(picked)


def last_words(text: str, max_chars: int) -> str:
    """The end of text, at most max_chars long, starting at a whole word."""
    tail = text[-max_chars:]
    first_space = tail.find(" ")
    if first_space == -1:
        return tail
    return tail[first_space + 1 :]