"""Make sure no chunk is longer than the embedding model can read.

The chunker counts characters, but the model reads tokens, and how many
characters make a token depends on the text: about 4 for English prose,
under 2 for tables full of pipes, dots and numbers. A chunk over the limit
is silently cut off by the model, so the end of it is never embedded.

This counts real tokens with the model's own tokenizer and splits any chunk
that is too long. It doesn't care why a chunk is long, so it keeps working
whatever the parser or chunker produce.
"""

from dataclasses import replace

from app.chunking.models import Chunk
from app.chunking.splitting import split_paragraph, split_table

# Aim a little under the limit: a part's own text can be denser than the
# chunk it came from.
SAFETY_MARGIN = 0.9


def fit_to_token_limit(chunks: list[Chunk], tokenizer, max_tokens: int) -> list[Chunk]:
    """Split every chunk whose embedded text is over max_tokens; number them all again."""
    fitted = []
    for chunk in chunks:
        for text in split_to_fit_tokens(chunk, tokenizer, max_tokens):
            fitted.append(replace(chunk, text=text))

    renumbered = []
    for index, chunk in enumerate(fitted):
        renumbered.append(replace(chunk, index=index))
    return renumbered


def split_to_fit_tokens(chunk: Chunk, tokenizer, max_tokens: int) -> list[str]:
    """The chunk's text, split into parts that each fit in max_tokens (with the section)."""
    tokens = count_tokens(tokenizer, chunk.text_for_embedding)
    if tokens <= max_tokens:
        return [chunk.text]

    # Turn the token limit into a character budget, using this chunk's own
    # characters per token (1.3 for a pin table, 4 for prose).
    chars_per_token = len(chunk.text_for_embedding) / tokens
    budget = int(max_tokens * chars_per_token * SAFETY_MARGIN) - len(chunk.section) - 2

    if "\n" in chunk.text:
        parts = split_table(chunk.text, budget)  # by lines; a Markdown table repeats its header
    else:
        parts = split_paragraph(chunk.text, budget)  # by sentences
    if len(parts) == 1:
        parts = split_in_half(chunk.text)  # one line or sentence too long to split further

    # A part can still be too long if its text is denser than the chunk's average.
    result = []
    for part in parts:
        result.extend(split_to_fit_tokens(replace(chunk, text=part), tokenizer, max_tokens))
    return result


def count_tokens(tokenizer, text: str) -> int:
    """Tokens the model would read, including the 2 it adds at the start and end."""
    return len(tokenizer(text)["input_ids"])


def split_in_half(text: str) -> list[str]:
    """Last resort: cut at the space nearest the middle (or the middle, if there is none)."""
    middle = len(text) // 2
    cut = text.rfind(" ", 0, middle)
    if cut <= 0:
        cut = middle
    return [text[:cut].strip(), text[cut:].strip()]