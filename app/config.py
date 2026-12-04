from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "MASTER AI"
    database_url: str = "sqlite:///./master_ai.db"
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "qwen2.5:7b"
    ollama_timeout_seconds: int = 120
    simulate_if_model_offline: bool = True
    worker_enabled: bool = False
    worker_interval_seconds: int = 30
    min_free_ram_mb: int = 1500
    max_cpu_pct: float = 92.0
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


settings = Settings()
