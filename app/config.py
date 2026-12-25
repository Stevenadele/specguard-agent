from pathlib import Path

from dotenv import load_dotenv
from pydantic_settings import BaseSettings, SettingsConfigDict

# Export .env variables (e.g., GEMINI_API_KEY) into os.environ for LiteLLM
load_dotenv()


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    llm_mode: str = "offline"  # "offline" or "litellm"
    fast_model: str = "openai/gpt-4o-mini"
    reasoning_model: str = "openai/gpt-4o"
    fallback_model: str = "deepseek/deepseek-chat"

    embedding_mode: str = "local"  # "local" or "litellm"
    embedding_model: str = "openai/text-embedding-3-small"

    knowledge_base_dir: Path = Path("data/knowledge_base")
    warehouse_db_path: Path = Path("data/quality_warehouse.db")
    rag_index_path: Path = Path("data/rag_index.json")

    sandbox_timeout_sec: int = 5
    sandbox_max_rows: int = 200
    rag_min_score_threshold: float = 0.08


settings = Settings()
