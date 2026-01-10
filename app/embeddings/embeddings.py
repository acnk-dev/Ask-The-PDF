"""Turn text into vectors with BGE-large, using sentence-transformers.

Call load_model() once before embedding: the API does at startup (see main.py),
and each script that embeds does it itself.
Every vector has 1024 numbers, normalised to length 1.
"""

from sentence_transformers import SentenceTransformer

from app.chunking.models import Chunk
from app.config import settings
from app.embeddings.token_limit import fit_to_token_limit

# BGE recommends this in front of questions, not passages, when searching.
QUERY_INSTRUCTION = "Represent this sentence for searching relevant passages: "
# How many texts go through the model at once. Bigger is faster but uses more memory.
BATCH_SIZE = 16

model: SentenceTransformer | None = None


def load_model() -> None:
    """Load the model; the first time, this downloads it (about 1.3 GB)."""
    global model
    # device=None lets sentence-transformers pick: the GPU if there is one, else the CPU.
    model = SentenceTransformer(settings.embedding_model, device=settings.embedding_device)


def embed_chunks(chunks: list[Chunk]) -> tuple[list[Chunk], list[list[float]]]:
    """Embed chunks, first splitting any that are longer than the model can read.

    Returns the chunks that were actually embedded (some may have been split,
    and all are numbered again) and one vector for each.
    """
    model = loaded_model()
    fitted = fit_to_token_limit(chunks, model.tokenizer, model.max_seq_length)
    vectors = embed_passages([chunk.text_for_embedding for chunk in fitted])
    return fitted, vectors


def embed_passages(texts: list[str]) -> list[list[float]]:
    """One vector per text, for storing chunks."""
    vectors = loaded_model().encode(texts, batch_size=BATCH_SIZE, normalize_embeddings=True)
    return vectors.tolist()


def embed_query(question: str) -> list[float]:
    """The vector for a question, with BGE's search instruction in front."""
    vector = loaded_model().encode(QUERY_INSTRUCTION + question, normalize_embeddings=True)
    return vector.tolist()


def check_model() -> dict:
    """For /health: is the model loaded?"""
    return {"status": "up" if model is not None else "down", "model": settings.embedding_model}


def loaded_model() -> SentenceTransformer:
    if model is None:
        raise RuntimeError("Embedding model not loaded: call load_model() at startup")
    return model