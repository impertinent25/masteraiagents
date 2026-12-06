from typing import Optional
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "MASTER AI"
    database_url: str = "sqlite:///./master_ai.db"
    llm_provider: str = "ollama"
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "qwen2.5:7b"
    ollama_timeout_seconds: int = 240
    # Janela de contexto do modelo (tokens). 4096 cabe folgado num PC de 16 GB; máquina
    # forte pode usar 8192 ou mais. O espaço para fontes no prompt cresce junto.
    ollama_num_ctx: int = 4096
    ollama_temperature: float = 0.3
    # Quanto tempo o Ollama mantém o modelo carregado depois de responder ("10m", "1h",
    # "-1" = sempre). Vazio = padrão do Ollama (5 min). Mais tempo = menos espera na
    # próxima pergunta, mas segura RAM/VRAM.
    ollama_keep_alive: Optional[str] = None
    # Busca por significado (v2.8): modelo de embeddings do Ollama. bge-m3 é multilíngue
    # (bom em português), ~1,2 GB. Desligue com EMBEDDINGS_ENABLED=false.
    embeddings_enabled: bool = True
    embed_model: str = "bge-m3"
    embed_timeout_seconds: float = 20.0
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
    claude_sync_interval_minutes: int = 2
    obsidian_vault: Optional[str] = None
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


settings = Settings()
