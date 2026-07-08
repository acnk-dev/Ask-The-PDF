"""Score how well each chunk answers a question, with a cross-encoder
(BGE reranker, via sentence-transformers).

Search is fast because each chunk's vector was made at upload, before any question
existed. A cross-encoder reads the question and one chunk together and scores how
well that chunk answers that question: much more precise, but nothing can be
precomputed, so it only runs on the ~20 candidates search already found.

    search    finds the right chunk somewhere in the top 20   (recall)
    reranker  puts it at the top, so it makes the top 5        (precision)

The model is loaded once at startup (see main.py), like the embedding model.
The sorting happens in search.py.
"""

from sentence_transformers import CrossEncoder

from app.config import settings

# The model reads at most 512 tokens of question + chunk together; longer is cut off.
MAX_TOKENS = 512

model: CrossEncoder | None = None


def load_model() -> None:
    """Load the model; the first time, this downloads it (about 1.1 GB)."""
    global model
    model = CrossEncoder(settings.rerank_model, max_length=MAX_TOKENS, device=settings.embedding_device)


def score_chunks(question: str, chunk_texts: list[str]) -> list[float]:
    """One score per chunk, between 0 and 1: how well it answers the question."""
    if not chunk_texts:
        return []

    pairs = []
    for text in chunk_texts:
        pairs.append((question, text))

    scores = loaded_model().predict(pairs)
    return scores.tolist()


def loaded_model() -> CrossEncoder:
    if model is None:
        raise RuntimeError("Reranker not loaded: call load_model() at startup")
    return model