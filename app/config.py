from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str

    chunk_max_chars: int = 1000
    chunk_overlap_sentences: int = 1

    embedding_model: str = "BAAI/bge-large-en-v1.5"
    embedding_device: str | None = None  # None: GPU if available, else CPU; or "cpu" / "cuda"

    # Which searches find the chunks: "vector", "keyword" or "hybrid" (both).
    # In .env: SEARCH_MODE=vector to force , default hybrid mode
    search_mode: Literal["vector", "keyword", "hybrid"] = "hybrid"

    # Re-sort the search candidates with a cross-encoder before the LLM gets them.
    # In .env: RERANK=false default is now Reranker always runs
    rerank: bool = True
    # rerank_model: str = "BAAI/bge-reranker-base"
    rerank_model: str = "BAAI/bge-reranker-v2-m3" # Model switched because reranker-base was not good at reranking

    groq_api_key: str
    groq_model: str = "openai/gpt-oss-120b"

    upload_dir: str = "data/uploads"
    max_upload_mb: int = 50

    # Websites allowed to call the API from a browser: the React dev server.
    # In .env as JSON: CORS_ORIGINS=["http://localhost:5173"]
    cors_origins: list[str] = ["http://localhost:5173"]


settings = Settings()