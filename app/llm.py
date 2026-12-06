import re
from typing import Optional
import httpx
from .config import settings


class LocalModelError(RuntimeError):
    pass


class LocalModelTimeout(LocalModelError):
    """O modelo existe e está online, mas demorou demais para responder."""


class LocalModelOffline(LocalModelError):
    """Não foi possível nem conectar ao provedor (ex.: Ollama desligado)."""


_THINK_BLOCK = re.compile(r"<think>[\s\S]*?</think>", re.IGNORECASE)


def clean_answer(text: str) -> str:
    """Remove o raciocínio interno (<think>...</think>) de modelos como deepseek-r1."""
    text = _THINK_BLOCK.sub("", text or "")
    if "</think>" in text.lower():
        text = re.split(r"</think>", text, flags=re.IGNORECASE)[-1]
    return text.strip()


def configured_providers() -> dict[str, dict]:
    return {
        "ollama": {
            "configured": True,
            "model": settings.ollama_model,
            "local": True,
            "num_ctx": settings.ollama_num_ctx,
            "keep_alive": settings.ollama_keep_alive or "padrão do Ollama",
        },
        "openai": {"configured": bool(settings.openai_api_key), "model": settings.openai_model, "local": False},
        "gemini": {"configured": bool(settings.gemini_api_key), "model": settings.gemini_model, "local": False},
        "anthropic": {"configured": bool(settings.anthropic_api_key), "model": settings.anthropic_model, "local": False},
    }


async def _generate_ollama(system_prompt: str, user_prompt: str, on_progress=None, model_override: Optional[str] = None, on_token=None, history: Optional[list[dict]] = None) -> str:
    use_stream = (on_progress is not None) or (on_token is not None)
    model = model_override or settings.ollama_model
    payload = {
        "model": model,
        "stream": use_stream,
        "messages": [{"role": "system", "content": system_prompt}, *(history or []), {"role": "user", "content": user_prompt}],
        "options": {"temperature": settings.ollama_temperature, "num_ctx": settings.ollama_num_ctx},
    }
    if settings.ollama_keep_alive:
        payload["keep_alive"] = settings.ollama_keep_alive
    url = settings.ollama_base_url.rstrip("/") + "/api/chat"
    timeout = httpx.Timeout(settings.ollama_timeout_seconds, connect=10.0)
    try:
        return await _ollama_request(url, payload, use_stream, on_progress, on_token, timeout)
    except httpx.TimeoutException as exc:
        raise LocalModelTimeout(
            f"o modelo {model} não respondeu em {settings.ollama_timeout_seconds}s "
            "(pesado demais para a RAM livre agora; tente qwen2.5:7b)"
        ) from exc
    except httpx.ConnectError as exc:
        raise LocalModelOffline(f"Ollama offline em {settings.ollama_base_url} ({exc or type(exc).__name__})") from exc


async def _ollama_request(url, payload, use_stream, on_progress, on_token, timeout) -> str:
    import json as _json
    async with httpx.AsyncClient(timeout=timeout, trust_env=False) as client:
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
        answer = clean_answer(answer)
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


def _flatten_history(history: Optional[list[dict]], user_prompt: str) -> str:
    if not history:
        return user_prompt
    lines = [f"[{'Usuário' if h['role'] == 'user' else 'Assistente'}]: {h['content']}" for h in history]
    return "Conversa até aqui:\n" + "\n\n".join(lines) + f"\n\nNova mensagem do usuário:\n{user_prompt}"


async def generate(system_prompt: str, user_prompt: str, provider: Optional[str] = None, on_progress=None, ollama_model: Optional[str] = None, on_token=None, history: Optional[list[dict]] = None) -> tuple[str, str]:
    """history: lista de {"role": "user"|"assistant", "content": str}, sem a mensagem atual."""
    chosen = (provider or settings.llm_provider or "ollama").lower()
    try:
        if chosen == "ollama":
            return await _generate_ollama(system_prompt, user_prompt, on_progress=on_progress, model_override=ollama_model, on_token=on_token, history=history), "ollama"
        flat = _flatten_history(history, user_prompt)
        if chosen == "openai":
            return await _generate_openai(system_prompt, flat), "openai"
        if chosen == "gemini":
            return await _generate_gemini(system_prompt, flat), "gemini"
        if chosen == "anthropic":
            return await _generate_anthropic(system_prompt, flat), "anthropic"
        raise LocalModelError(f"Provedor desconhecido: {chosen}")
    except LocalModelError:
        raise
    except httpx.TimeoutException as exc:
        raise LocalModelTimeout(f"{chosen}: sem resposta dentro do tempo limite") from exc
    except httpx.ConnectError as exc:
        raise LocalModelOffline(f"{chosen}: não foi possível conectar ({type(exc).__name__})") from exc
    except (httpx.HTTPError, ValueError, KeyError) as exc:
        raise LocalModelError(f"{chosen}: {type(exc).__name__}: {exc}") from exc
