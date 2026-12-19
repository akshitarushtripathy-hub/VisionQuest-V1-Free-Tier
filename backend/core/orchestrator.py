from __future__ import annotations

from collections.abc import AsyncIterator
from typing import TypedDict

from langgraph.graph import END, START, StateGraph

from backend.core.providers import ProviderError, stream_groq, stream_ollama
from backend.core.settings import AppSettings, groq_api_key


class RouteState(TypedDict, total=False):
    preferred_provider: str
    fallback_enabled: bool
    groq_configured: bool
    candidates: list[str]


class ModelOrchestrator:
    """Routes each turn with a small LangGraph workflow, then streams via provider APIs."""

    def __init__(self) -> None:
        graph = StateGraph(RouteState)
        graph.add_node("choose_provider", self._choose_provider)
        graph.add_edge(START, "choose_provider")
        graph.add_edge("choose_provider", END)
        self._router = graph.compile()

    @staticmethod
    def _choose_provider(state: RouteState) -> dict:
        preferred = state["preferred_provider"]
        configured = state["groq_configured"]
        if preferred == "auto":
            candidates = ["groq", "ollama"] if configured else ["ollama", "groq"]
        else:
            candidates = [preferred]
            if state["fallback_enabled"]:
                candidates.append("ollama" if preferred == "groq" else "groq")
        if not configured:
            candidates = [provider for provider in candidates if provider != "groq"]
        return {"candidates": candidates}

    async def stream(self, settings: AppSettings, messages: list[dict]) -> AsyncIterator[tuple[str, str, str]]:
        route = await self._router.ainvoke(
            {
                "preferred_provider": settings.preferred_provider,
                "fallback_enabled": settings.fallback_enabled,
                "groq_configured": bool(groq_api_key()),
            }
        )
        last_error: ProviderError | None = None
        for provider in route.get("candidates", []):
            yielded = False
            try:
                source = stream_groq(settings, messages) if provider == "groq" else stream_ollama(settings, messages)
                async for chunk in source:
                    yielded = True
                    model = settings.groq_model if provider == "groq" else settings.ollama_model
                    yield provider, model, chunk
                if yielded:
                    return
                # An empty stream is a valid but unusable response. Try the fallback.
                last_error = ProviderError(provider, "Provider returned an empty response")
            except ProviderError as exc:
                last_error = exc
                if yielded:
                    raise
        if last_error:
            raise last_error
        if settings.preferred_provider == "groq" and not groq_api_key():
            raise ProviderError("groq", "GROQ_API_KEY is not configured and no fallback is available", retryable=False)
        raise ProviderError("routing", "No AI provider is currently configured", retryable=False)
