from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

_APP_DIR = Path(__file__).resolve().parent
_REVIEW_BOT_DIR = _APP_DIR.parent
_REPO_ROOT_DIR = _REVIEW_BOT_DIR.parent


class Settings(BaseSettings):
    """Application settings loaded from environment variables or .env."""

    model_config = SettingsConfigDict(
        env_file=(str(_REPO_ROOT_DIR / ".env"), str(_REVIEW_BOT_DIR / ".env"), ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    github_app_id: str = ""
    github_webhook_secret: str = ""
    github_private_key: str = ""
    github_private_key_path: str = ""
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.1-flash-lite"
    gemini_embedding_model: str = "gemini-embedding-001"
    db_path: str = "review_bot.db"
    max_diff_files: int = 50
    max_diff_lines: int = 3000
    max_inline_comments: int = 5
    min_severity: str = "medium"
    retrieval_token_budget: int = 4000

    def load_private_key(self) -> str:
        """Return the GitHub App PEM private key from env or file path."""
        if self.github_private_key:
            return self.github_private_key.replace("\\n", "\n")
        if self.github_private_key_path:
            raw_path = Path(self.github_private_key_path)
            candidates = [raw_path, _REVIEW_BOT_DIR / raw_path, _REPO_ROOT_DIR / raw_path]
            for path in candidates:
                if path.is_file():
                    return path.read_text(encoding="utf-8")
        raise ValueError("GitHub App private key is not configured.")


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings."""
    return Settings()
