from __future__ import annotations

import importlib.util
import os
from pathlib import Path
from typing import Any

from backend.core.settings import AppSettings, groq_api_key


class VoiceConfigurationError(RuntimeError):
    """A selected voice provider is missing credentials or an optional package."""


SYSTEM_INSTRUCTION = (
    "You are VISIONQUEST, a friendly, clear voice assistant. Keep spoken replies natural "
    "and concise. Avoid markdown, lists, and emoji unless the user asks for them."
)


def voice_provider_status() -> dict[str, Any]:
    stt_choice = os.getenv("VOICE_STT_PROVIDER", "auto").strip().lower()
    tts_choice = os.getenv("VOICE_TTS_PROVIDER", "groq").strip().lower()
    deepgram_key = bool(os.getenv("DEEPGRAM_API_KEY"))
    groq_key = bool(groq_api_key())
    if stt_choice == "auto":
        stt_choice = "deepgram" if deepgram_key else "groq-whisper" if groq_key else "none"
    if tts_choice == "piper":
        try:
            piper_installed = importlib.util.find_spec("piper") is not None
        except (ImportError, ValueError):
            piper_installed = False
        tts_configured = piper_installed and bool(os.getenv("PIPER_VOICE"))
    else:
        tts_configured = groq_key
    return {
        "stt": {
            "provider": stt_choice,
            "configured": (deepgram_key if stt_choice == "deepgram" else groq_key if stt_choice == "groq-whisper" else False),
            "streaming": stt_choice == "deepgram",
        },
        "tts": {
            "provider": tts_choice,
            "configured": tts_configured,
            "streaming": True,
        },
        "llm": {"groq_configured": groq_key},
    }


def create_stt_service():
    """Select a live STT provider, or Groq's VAD-segmented Whisper fallback."""
    choice = os.getenv("VOICE_STT_PROVIDER", "auto").strip().lower()
    deepgram_key = os.getenv("DEEPGRAM_API_KEY")
    key = groq_api_key()
    if choice == "auto":
        choice = "deepgram" if deepgram_key else "groq-whisper" if key else "none"
    if choice == "deepgram":
        if not deepgram_key:
            raise VoiceConfigurationError(
                "Live transcription needs DEEPGRAM_API_KEY. Set VOICE_STT_PROVIDER=groq-whisper "
                "to use segmented Groq Whisper instead."
            )
        from pipecat.services.deepgram.stt import DeepgramSTTService

        return DeepgramSTTService(
            api_key=deepgram_key,
            sample_rate=16000,
            settings=DeepgramSTTService.Settings(
                model=os.getenv("DEEPGRAM_STT_MODEL", "nova-3"),
                language=os.getenv("DEEPGRAM_LANGUAGE", "en-US"),
                interim_results=True,
                smart_format=True,
                punctuate=True,
                endpointing=300,
            ),
        ), "deepgram", True
    if choice in {"groq", "groq-whisper"}:
        if not key:
            raise VoiceConfigurationError("Groq Whisper needs GROQ_API_KEY.")
        from pipecat.services.groq.stt import GroqSTTService

        return GroqSTTService(
            api_key=key,
            base_url=os.getenv("GROQ_BASE_URL", "https://api.groq.com/openai/v1"),
            settings=GroqSTTService.Settings(
                model=os.getenv("GROQ_STT_MODEL", "whisper-large-v3-turbo"),
                language=os.getenv("GROQ_STT_LANGUAGE", "en"),
            ),
        ), "groq-whisper", False
    raise VoiceConfigurationError("VOICE_STT_PROVIDER must be auto, deepgram, or groq-whisper.")


def create_tts_service():
    choice = os.getenv("VOICE_TTS_PROVIDER", "groq").strip().lower()
    if choice == "groq":
        key = groq_api_key()
        if not key:
            raise VoiceConfigurationError("Groq speech synthesis needs GROQ_API_KEY.")
        from pipecat.services.groq.tts import GroqTTSService

        return GroqTTSService(
            api_key=key,
            settings=GroqTTSService.Settings(
                model=os.getenv("GROQ_TTS_MODEL", "canopylabs/orpheus-v1-english"),
                voice=os.getenv("GROQ_TTS_VOICE", "autumn"),
                language="en",
            ),
            text_aggregation_mode="sentence",
        ), "groq"
    if choice == "piper":
        voice = os.getenv("PIPER_VOICE", "").strip()
        if not voice:
            raise VoiceConfigurationError("Set PIPER_VOICE to a Piper voice model name before use.")
        try:
            from pipecat.services.piper.tts import PiperTTSService
        except ImportError as exc:
            raise VoiceConfigurationError(
                "Piper is optional. Run scripts/install-piper.sh, then restart VISIONQUEST."
            ) from exc
        return PiperTTSService(
            voice_id=voice,
            download_dir=Path(__file__).resolve().parents[2] / "data" / "piper-voices",
            use_cuda=False,
        ), "piper"
    raise VoiceConfigurationError("VOICE_TTS_PROVIDER must be groq or piper.")


def create_llm_service(settings: AppSettings):
    key = groq_api_key()
    provider = settings.preferred_provider
    if provider == "auto":
        provider = "groq" if key else "ollama"
    if provider == "groq":
        if not key:
            if settings.fallback_enabled:
                provider = "ollama"
            else:
                raise VoiceConfigurationError("Groq responses need GROQ_API_KEY.")
    if provider == "ollama":
        from pipecat.services.openai.llm import OpenAILLMService

        return OpenAILLMService(
            api_key="ollama-local",
            base_url=f"{settings.ollama_base_url.rstrip('/')}/v1",
            settings=OpenAILLMService.Settings(
                model=settings.ollama_model,
                system_instruction=SYSTEM_INSTRUCTION,
                temperature=settings.temperature,
                max_tokens=settings.max_tokens,
            ),
        ), "ollama", settings.ollama_model
    from pipecat.services.groq.llm import GroqLLMService

    return GroqLLMService(
        api_key=key or "",
        base_url=settings.groq_base_url,
        settings=GroqLLMService.Settings(
            model=settings.groq_model,
            system_instruction=SYSTEM_INSTRUCTION,
            temperature=settings.temperature,
            max_tokens=settings.max_tokens,
        ),
    ), "groq", settings.groq_model
