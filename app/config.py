from pydantic_settings import BaseSettings, SettingsConfigDict
from typing import Literal

class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str
    chunk_max_chars: int = 1000
    chunk_overlap_sentences: int = 1
    embedding_model: str = "BAAI/bge-large-en-v1.5"
    embedding_device: str | None = None  # None: GPU if available, else CPU; or "cpu" / "cuda"

    groq_api_key: str
    groq_model: str = "openai/gpt-oss-120b"

    upload_dir: str = "data/uploads"
    max_upload_mb: int = 50
    cors_origins: list[str] = ["http://localhost:5173"]
    # Which searches find the chunks: "vector", "keyword" or "hybrid" (both).
    # In .env: SEARCH_MODE=vector
    search_mode: Literal["vector", "keyword", "hybrid"] = "hybrid"

settings = Settings()