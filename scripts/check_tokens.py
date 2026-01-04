"""Test script: check chunk lengths against the embedding model's token limit.

Not part of the app. Usage, from the project root:

    python -m scripts.check_tokens data/test1.pdf data/test3.pdf

For each PDF: chunks over the limit before fitting, and after (should be none).
"""

import sys

from app.chunking.chunker import make_chunks
from app.config import settings
from app.embeddings import embeddings
from app.embeddings.token_limit import count_tokens, fit_to_token_limit
from app.pdf.reader import read_pdf


def main() -> None:
    embeddings.load_model()
    model = embeddings.loaded_model()
    limit = model.max_seq_length  # 512 for BGE-large

    for path in sys.argv[1:]:
        pages, _ = read_pdf(path)
        chunks = make_chunks(pages, settings.chunk_max_chars, settings.chunk_overlap_sentences)
        fitted = fit_to_token_limit(chunks, model.tokenizer, limit)

        too_long = []
        for chunk in chunks:
            tokens = count_tokens(model.tokenizer, chunk.text_for_embedding)
            if tokens > limit:
                too_long.append((chunk, tokens))
        still_too_long = 0
        for chunk in fitted:
            if count_tokens(model.tokenizer, chunk.text_for_embedding) > limit:
                still_too_long += 1

        print(f"{path}: {len(chunks)} chunks, {len(too_long)} over {limit} tokens "
              f"-> {len(fitted)} chunks after fitting, {still_too_long} over")
        for chunk, tokens in too_long:
            chars_per_token = len(chunk.text_for_embedding) / tokens
            print(f"  chunk {chunk.index} page {chunk.page_number}: {tokens} tokens "
                  f"({chars_per_token:.1f} chars/token)  {chunk.text[:60]!r}")


if __name__ == "__main__":
    main()