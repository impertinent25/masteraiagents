import httpx
import psutil
from .config import settings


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
