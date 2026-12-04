from typing import Optional
import httpx
from .config import settings


class LocalModelError(RuntimeError):
    pass


def configured_providers() -> dict[str, dict]:
    return {
        "ollama": {"configured": True, "model": settings.ollama_model, "local": True},
        "openai": {"configured": bool(settings.openai_api_key), "model": settings.openai_model, "local": False},
        "gemini": {"configured": bool(settings.gemini_api_key), "model": settings.gemini_model, "local": False},
        "anthropic": {"configured": bool(settings.anthropic_api_key), "model": settings.anthropic_model, "local": False},
    }


async def _generate_ollama(system_prompt: str, user_prompt: str, on_progress=None, model_override: Optional[str] = None, on_token=None) -> str:
    import json as _json
    use_stream = (on_progress is not None) or (on_token is not None)
    payload = {
        "model": model_override or settings.ollama_model,
        "stream": use_stream,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        "options": {"temperature": 0.2, "num_ctx": 4096},
    }
    url = settings.ollama_base_url.rstrip("/") + "/api/chat"
    async with httpx.AsyncClient(timeout=settings.ollama_timeout_seconds, trust_env=False) as client:
        if not use_stream:
            response = await client.post(url, json=payload)
            response.raise_for_status()
            answer = response.json().get("message", {}).get("content", "")
        else:
            chunks = []
            async with client.stream("POST", url, json=payload) as response:
                response.raise_for_status()
                async for line in response.aiter_lines():
                    if not line:
                        continue
                    data = _json.loads(line)
                    token = data.get("message", {}).get("content", "")
                    if token:
                        chunks.append(token)
                        if on_token is not None:
                            on_token(token)
                        if on_progress is not None and len(chunks) % 30 == 0:
                            on_progress(len(chunks), "".join(chunks)[-120:])
            answer = "".join(chunks)
        if not answer:
            raise LocalModelError("Resposta vazia do Ollama")
        return answer[:12000]


async def _generate_openai(system_prompt: str, user_prompt: str) -> str:
    if not settings.openai_api_key:
        raise LocalModelError("OPENAI_API_KEY não configurada no .env")
    payload = {
        "model": settings.openai_model,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        "temperature": 0.2,
    }
    headers = {"Authorization": f"Bearer {settings.openai_api_key}"}
    async with httpx.AsyncClient(timeout=60) as client:
        r = await client.post(settings.openai_base_url.rstrip("/") + "/chat/completions", json=payload, headers=headers)
        r.raise_for_status()
        data = r.json()
        answer = data.get("choices", [{}])[0].get("message", {}).get("content", "")
        if not answer:
            raise LocalModelError("Resposta vazia da OpenAI")
        return answer[:12000]


async def _generate_gemini(system_prompt: str, user_prompt: str) -> str:
    if not settings.gemini_api_key:
        raise LocalModelError("GEMINI_API_KEY não configurada no .env")
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{settings.gemini_model}:generateContent"
    payload = {
        "systemInstruction": {"parts": [{"text": system_prompt}]},
        "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
        "generationConfig": {"temperature": 0.2},
    }
    async with httpx.AsyncClient(timeout=60) as client:
        r = await client.post(url, params={"key": settings.gemini_api_key}, json=payload)
        r.raise_for_status()
        data = r.json()
        parts = data.get("candidates", [{}])[0].get("content", {}).get("parts", [])
        answer = "".join(p.get("text", "") for p in parts)
        if not answer:
            raise LocalModelError("Resposta vazia do Gemini")
        return answer[:12000]


async def _generate_anthropic(system_prompt: str, user_prompt: str) -> str:
    if not settings.anthropic_api_key:
        raise LocalModelError("ANTHROPIC_API_KEY não configurada no .env")
    payload = {
        "model": settings.anthropic_model,
        "max_tokens": 2048,
        "system": system_prompt,
        "messages": [{"role": "user", "content": user_prompt}],
    }
    headers = {
        "x-api-key": settings.anthropic_api_key,
        "anthropic-version": "2023-06-01",
    }
    async with httpx.AsyncClient(timeout=60) as client:
        r = await client.post("https://api.anthropic.com/v1/messages", json=payload, headers=headers)
        r.raise_for_status()
        data = r.json()
        blocks = data.get("content", [])
        answer = "".join(b.get("text", "") for b in blocks if b.get("type") == "text")
        if not answer:
            raise LocalModelError("Resposta vazia da Anthropic")
        return answer[:12000]


async def generate(system_prompt: str, user_prompt: str, provider: Optional[str] = None, on_progress=None, ollama_model: Optional[str] = None, on_token=None) -> tuple[str, str]:
    chosen = (provider or settings.llm_provider or "ollama").lower()
    try:
        if chosen == "ollama":
            return await _generate_ollama(system_prompt, user_prompt, on_progress=on_progress, model_override=ollama_model, on_token=on_token), "ollama"
        if chosen == "openai":
            return await _generate_openai(system_prompt, user_prompt), "openai"
        if chosen == "gemini":
            return await _generate_gemini(system_prompt, user_prompt), "gemini"
        if chosen == "anthropic":
            return await _generate_anthropic(system_prompt, user_prompt), "anthropic"
        raise LocalModelError(f"Provedor desconhecido: {chosen}")
    except (httpx.HTTPError, ValueError, KeyError) as exc:
        raise LocalModelError(f"{chosen}: {exc}") from exc
