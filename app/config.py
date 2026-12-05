from typing import Optional
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "MASTER AI"
    database_url: str = "sqlite:///./master_ai.db"
    llm_provider: str = "ollama"
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "qwen2.5:7b"
    ollama_timeout_seconds: int = 120
    openai_api_key: Optional[str] = None
    openai_base_url: str = "https://api.openai.com/v1"
    openai_model: str = "gpt-4o-mini"
    gemini_api_key: Optional[str] = None
    gemini_model: str = "gemini-2.5-flash"
    anthropic_api_key: Optional[str] = None
    anthropic_model: str = "claude-3-5-sonnet-latest"
    simulate_if_model_offline: bool = True
    worker_enabled: bool = False
    worker_interval_seconds: int = 30
    min_free_ram_mb: int = 1500
    max_cpu_pct: float = 92.0
    share_token: Optional[str] = None
    claude_sync_enabled: bool = True
    claude_sync_interval_minutes: int = 10
    obsidian_vault: Optional[str] = None
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


settings = Settings()
