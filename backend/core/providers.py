from __future__ import annotations

import json
from collections.abc import AsyncIterator

import httpx

from backend.core.settings import AppSettings, groq_api_key


class ProviderError(Exception):
    def __init__(
        self,
        provider: str,
        reason: str,
        status_code: int | None = None,
        retryable: bool | None = None,
    ) -> None:
        super().__init__(reason)
        self.provider = provider
        self.reason = reason
        self.status_code = status_code
        self.retryable = retryable if retryable is not None else status_code is None or status_code == 429 or status_code >= 500


def _http_error(provider: str, status_code: int) -> ProviderError:
    return ProviderError(provider, f"Provider returned HTTP {status_code}", status_code)


async def stream_groq(settings: AppSettings, messages: list[dict]) -> AsyncIterator[str]:
    api_key = groq_api_key()
    if not api_key:
        raise ProviderError("groq", "GROQ_API_KEY is not configured", retryable=False)
    payload = {
        "model": settings.groq_model,
        "messages": messages,
        "stream": True,
        "temperature": settings.temperature,
        "max_completion_tokens": settings.max_tokens,
    }
    timeout = httpx.Timeout(connect=8, read=90, write=15, pool=8)
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            async with client.stream(
                "POST",
                f"{settings.groq_base_url}/chat/completions",
                headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
                json=payload,
            ) as response:
                if response.status_code >= 400:
                    raise _http_error("groq", response.status_code)
                async for line in response.aiter_lines():
                    if not line.startswith("data:"):
                        continue
                    data = line[5:].strip()
                    if not data or data == "[DONE]":
                        continue
                    try:
                        event = json.loads(data)
                        content = event.get("choices", [{}])[0].get("delta", {}).get("content")
                    except (json.JSONDecodeError, IndexError, AttributeError, TypeError):
                        continue
                    if isinstance(content, str) and content:
                        yield content
    except ProviderError:
        raise
    except httpx.TimeoutException as exc:
        raise ProviderError("groq", "The Groq request timed out") from exc
    except httpx.HTTPError as exc:
        raise ProviderError("groq", "Could not connect to Groq") from exc


async def stream_ollama(settings: AppSettings, messages: list[dict]) -> AsyncIterator[str]:
    payload = {
        "model": settings.ollama_model,
        "messages": messages,
        "stream": True,
        "options": {"temperature": settings.temperature, "num_predict": settings.max_tokens},
    }
    timeout = httpx.Timeout(connect=2, read=120, write=15, pool=5)
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            async with client.stream("POST", f"{settings.ollama_base_url}/api/chat", json=payload) as response:
                if response.status_code >= 400:
                    raise _http_error("ollama", response.status_code)
                async for line in response.aiter_lines():
                    if not line:
                        continue
                    try:
                        event = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    content = event.get("message", {}).get("content")
                    if isinstance(content, str) and content:
                        yield content
    except ProviderError:
        raise
    except httpx.TimeoutException as exc:
        raise ProviderError("ollama", "The Ollama request timed out") from exc
    except httpx.HTTPError as exc:
        raise ProviderError("ollama", "Could not connect to Ollama") from exc


async def probe_providers(settings: AppSettings) -> dict:
    status = {
        "groq": {"configured": bool(groq_api_key()), "available": False, "model": settings.groq_model},
        "ollama": {"configured": True, "available": False, "model": settings.ollama_model, "model_installed": False},
    }
    timeout = httpx.Timeout(connect=0.7, read=1.2, write=0.7, pool=0.7)
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            if status["groq"]["configured"]:
                try:
                    response = await client.get(
                        f"{settings.groq_base_url}/models",
                        headers={"Authorization": f"Bearer {groq_api_key()}"},
                    )
                    if response.is_success:
                        status["groq"]["available"] = True
                except httpx.HTTPError:
                    pass
            response = await client.get(f"{settings.ollama_base_url}/api/tags")
            if response.is_success:
                status["ollama"]["available"] = True
                names = [entry.get("name", "") for entry in response.json().get("models", [])]
                status["ollama"]["model_installed"] = any(
                    name == settings.ollama_model or name.split(":")[0] == settings.ollama_model.split(":")[0]
                    for name in names
                )
    except (httpx.HTTPError, ValueError):
        pass
    return status
