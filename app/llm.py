import httpx
from .config import settings

class LocalModelError(RuntimeError):
    pass

async def generate(system_prompt: str, user_prompt: str) -> str:
    payload = {
        "model": settings.ollama_model,
        "stream": False,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt}
        ],
        "options": {"temperature": 0.2, "num_ctx": 4096}
    }
    try:
        async with httpx.AsyncClient(timeout=settings.ollama_timeout_seconds, trust_env=False) as client:
            response = await client.post(settings.ollama_base_url.rstrip("/") + "/api/chat", json=payload)
            response.raise_for_status()
            answer = response.json().get("message", {}).get("content", "")
            if not answer:
                raise LocalModelError("Resposta vazia do Ollama")
            return answer[:12000]
    except (httpx.HTTPError, ValueError) as exc:
        raise LocalModelError(str(exc)) from exc
