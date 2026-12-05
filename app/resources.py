import time
import httpx
import psutil
from .config import settings

_cache_ps: dict = {"t": 0.0, "nomes": []}


def modelo_carregado(nome: str | None = None) -> bool:
    """True se o Ollama já tem o modelo na memória (/api/ps). Cache de 5s; falha = False."""
    alvo = (nome or settings.ollama_model or "").split(":")[0]
    agora = time.monotonic()
    if agora - _cache_ps["t"] > 5:
        try:
            r = httpx.get(settings.ollama_base_url.rstrip("/") + "/api/ps", timeout=1.0, trust_env=False)
            r.raise_for_status()
            _cache_ps["nomes"] = [m.get("name", "") for m in r.json().get("models", [])]
        except Exception:
            _cache_ps["nomes"] = []
        _cache_ps["t"] = agora
    return any(n.split(":")[0] == alvo for n in _cache_ps["nomes"]) if alvo else bool(_cache_ps["nomes"])


def get_resource_snapshot() -> dict:
    vm = psutil.virtual_memory()
    cpu_pct = psutil.cpu_percent(interval=0.1)
    return {
        "ram_total_mb": round(vm.total / (1024 * 1024)),
        "ram_available_mb": round(vm.available / (1024 * 1024)),
        "ram_used_pct": round(vm.percent, 1),
        "cpu_used_pct": round(cpu_pct, 1),
    }


async def check_ollama_ready() -> dict:
    url = settings.ollama_base_url.rstrip("/") + "/api/tags"
    try:
        async with httpx.AsyncClient(timeout=3.0, trust_env=False) as client:
            r = await client.get(url)
            r.raise_for_status()
            models = [m.get("name") for m in r.json().get("models", [])]
            return {"online": True, "models": models}
    except Exception as exc:
        return {"online": False, "error": str(exc), "models": []}


def can_run_llm_safely(
    min_free_ram_mb: int | None = None,
    max_cpu_pct: float | None = None,
) -> tuple[bool, str, dict]:
    snap = get_resource_snapshot()
    min_ram = settings.min_free_ram_mb if min_free_ram_mb is None else min_free_ram_mb
    max_cpu = settings.max_cpu_pct if max_cpu_pct is None else max_cpu_pct

    if snap["ram_available_mb"] < min_ram:
        # O modelo já carregado ocupa a RAM que o gate mede: nesse caso ele responde sem carregar nada.
        if modelo_carregado():
            return True, f"RAM livre {snap['ram_available_mb']} MB, mas o modelo já está carregado no Ollama.", snap
        return (
            False,
            f"RAM disponível ({snap['ram_available_mb']} MB) abaixo do mínimo ({min_ram} MB).",
            snap,
        )
    if snap["cpu_used_pct"] > max_cpu:
        return (
            False,
            f"CPU ({snap['cpu_used_pct']}%) acima do limite ({max_cpu}%).",
            snap,
        )
    return True, "Recursos dentro dos limites operacionais.", snap
