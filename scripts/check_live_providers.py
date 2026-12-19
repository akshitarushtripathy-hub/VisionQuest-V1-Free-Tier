from __future__ import annotations

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend.core.orchestrator import ModelOrchestrator
from backend.core.providers import ProviderError, probe_providers
from backend.core.settings import settings_store


async def check_provider(settings, provider: str) -> None:
    configured = settings.model_copy(update={"preferred_provider": provider, "fallback_enabled": False, "max_tokens": 24})
    chunks = []
    async for _, _, text in ModelOrchestrator().stream(
        configured,
        [
            {"role": "system", "content": "Reply with exactly OK."},
            {"role": "user", "content": "Say OK."},
        ],
    ):
        chunks.append(text)
    if not "".join(chunks).strip():
        raise ProviderError(provider, "The live test returned an empty answer")


async def main() -> int:
    settings = settings_store.get()
    providers = await probe_providers(settings)
    failures = 0
    for provider in ("groq", "ollama"):
        state = providers[provider]
        if provider == "groq" and not state["configured"]:
            print("SKIP Groq: GROQ_API_KEY is not configured.")
            continue
        if not state["available"]:
            if provider == "ollama" and not state["model_installed"]:
                print(f"SKIP Ollama: server/model unavailable ({state['model']}).")
                continue
            print(f"FAIL {provider.title()}: configured provider is not reachable.")
            failures += 1
            continue
        if provider == "ollama" and not state["model_installed"]:
            print(f"SKIP Ollama: model is not installed ({state['model']}).")
            continue
        try:
            await check_provider(settings, provider)
            print(f"PASS {provider.title()} live generation ({state['model']}).")
        except Exception as exc:
            print(f"FAIL {provider.title()} live generation: {exc}")
            failures += 1
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
