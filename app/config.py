from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str
    chunk_max_chars: int = 1000
    chunk_overlap_sentences: int = 1

settings = Settings()