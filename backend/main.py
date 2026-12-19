from __future__ import annotations

import asyncio
import json
import logging
import os
import re
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any
from uuid import uuid4

from dotenv import load_dotenv
from fastapi import Body, FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from backend.core.events import (
    ASSISTANT_DELTA,
    ASSISTANT_ERROR,
    ASSISTANT_MESSAGE,
    ASSISTANT_MODEL_CHANGED,
    ASSISTANT_READY,
    ASSISTANT_THINKING,
    SESSION_HISTORY,
    SYSTEM_STATUS,
    USER_ACCEPTED,
)
from backend.core.orchestrator import ModelOrchestrator
from backend.core.providers import ProviderError, probe_providers
from backend.core.sessions import conversation_sessions
from backend.core.settings import PROJECT_ROOT, AppSettings, settings_store

load_dotenv(PROJECT_ROOT / ".env", override=False)
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger("visionquest")

ALLOWED_ORIGINS = {
    "http://localhost:5174",
    "http://127.0.0.1:5174",
    "http://localhost:4174",
    "http://127.0.0.1:4174",
}
ALLOWED_ORIGINS.update(
    origin.strip()
    for origin in os.getenv("VISIONQUEST_ALLOWED_ORIGINS", "").split(",")
    if origin.strip()
)
SESSION_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,80}$")


@asynccontextmanager
async def lifespan(_: FastAPI):
    yield
    logger.info("VISIONQUEST backend stopped")


app = FastAPI(title="VISIONQUEST Core", version="0.1.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=sorted(ALLOWED_ORIGINS),
    allow_credentials=False,
    allow_methods=["GET", "PUT"],
    allow_headers=["Content-Type"],
)
orchestrator = ModelOrchestrator()


def _voice_provider_status() -> dict[str, Any]:
    from backend.voice.providers import voice_provider_status

    return voice_provider_status()


class ClientEvent(BaseModel):
    model_config = ConfigDict(extra="forbid")
    type: str = Field(min_length=1, max_length=80)
    session_id: str | None = Field(default=None, max_length=80)
    message: str | None = Field(default=None, max_length=4000)


def _session_id(raw: str | None) -> str | None:
    if raw is None or not SESSION_ID_RE.fullmatch(raw):
        return None
    return raw


def _settings_response(settings: AppSettings) -> dict[str, Any]:
    # GROQ_API_KEY is intentionally never part of settings serialization.
    return settings.model_dump()


@app.get("/api/health")
async def health() -> dict:
    return {"status": "ok", "service": "visionquest-core"}


@app.get("/api/status")
async def status() -> dict:
    settings = settings_store.get()
    return {
        "backend": "online",
        "preferred_provider": settings.preferred_provider,
        "fallback_enabled": settings.fallback_enabled,
        "providers": await probe_providers(settings),
        "voice": _voice_provider_status(),
    }


@app.get("/api/settings")
async def get_settings() -> dict:
    return _settings_response(settings_store.get())


@app.put("/api/settings")
async def put_settings(patch: dict[str, Any] = Body(...)) -> dict:
    if len(patch) > len(AppSettings.model_fields):
        raise HTTPException(status_code=422, detail="Too many settings")
    try:
        updated = settings_store.update(patch)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail=exc.errors(include_input=False)) from exc
    logger.info("Settings updated: %s", ", ".join(sorted(patch)))
    return _settings_response(updated)


@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket) -> None:
    origin = websocket.headers.get("origin")
    if origin and origin not in ALLOWED_ORIGINS:
        await websocket.close(code=1008, reason="Origin is not allowed")
        return
    if not origin:
        # Native local clients may omit Origin; the server binds only to localhost by default.
        peer = websocket.client.host if websocket.client else ""
        if peer not in {"127.0.0.1", "::1", "localhost", "testclient"}:
            await websocket.close(code=1008, reason="Origin is required for non-local clients")
            return

    await websocket.accept()
    send_lock = asyncio.Lock()
    active: dict[str, asyncio.Task] = {}

    async def send(event_type: str, **payload: Any) -> None:
        async with send_lock:
            await websocket.send_json({"type": event_type, **payload})

    async def generate(session_id: str, request_id: str) -> None:
        settings = settings_store.get()
        history = conversation_sessions.messages(session_id)
        prompt = [{"role": "system", "content": "You are VISIONQUEST, a friendly, clear, capable personal AI assistant. Be conversational and concise."}]
        prompt.extend({"role": message["role"], "content": message["content"]} for message in history)
        accumulated: list[str] = []
        current_provider: str | None = None
        current_model: str | None = None
        try:
            await send(ASSISTANT_THINKING, session_id=session_id, request_id=request_id)
            async for provider, model, content in orchestrator.stream(settings, prompt):
                if provider != current_provider or model != current_model:
                    current_provider, current_model = provider, model
                    await send(
                        ASSISTANT_MODEL_CHANGED,
                        session_id=session_id,
                        request_id=request_id,
                        provider=provider,
                        model=model,
                    )
                accumulated.append(content)
                await send(
                    ASSISTANT_DELTA,
                    session_id=session_id,
                    request_id=request_id,
                    content=content,
                )
            answer = "".join(accumulated).strip()
            if not answer:
                raise ProviderError(current_provider or "provider", "Provider returned an empty response")
            item = conversation_sessions.add(session_id, "assistant", answer)
            logger.info("Assistant response completed session=%s provider=%s model=%s", session_id, current_provider, current_model)
            await send(
                ASSISTANT_MESSAGE,
                session_id=session_id,
                request_id=request_id,
                message={**item, "provider": current_provider, "model": current_model},
            )
            await send(ASSISTANT_READY, session_id=session_id, request_id=request_id)
        except asyncio.CancelledError:
            logger.info("Generation cancelled session=%s", session_id)
            await send(ASSISTANT_READY, session_id=session_id, request_id=request_id, cancelled=True)
            raise
        except ProviderError as exc:
            logger.warning("Provider request failed provider=%s reason=%s", exc.provider, exc.reason)
            await send(
                ASSISTANT_ERROR,
                session_id=session_id,
                request_id=request_id,
                code="provider_unavailable",
                message=f"{exc.provider.title()} could not complete this request. Check provider status or settings and try again.",
                retryable=exc.retryable,
            )
            await send(ASSISTANT_READY, session_id=session_id, request_id=request_id)
        except Exception:
            logger.exception("Unexpected assistant generation error")
            await send(
                ASSISTANT_ERROR,
                session_id=session_id,
                request_id=request_id,
                code="internal_error",
                message="VISIONQUEST encountered an unexpected error. Try again in a moment.",
                retryable=True,
            )
            await send(ASSISTANT_READY, session_id=session_id, request_id=request_id)

    try:
        await send(SYSTEM_STATUS, backend="online", providers=await probe_providers(settings_store.get()))
        await send(ASSISTANT_READY)
        while True:
            try:
                raw = await websocket.receive_json()
            except json.JSONDecodeError:
                await send(ASSISTANT_ERROR, code="invalid_request", message="Events must be valid JSON objects.")
                continue
            try:
                event = ClientEvent.model_validate(raw)
            except ValidationError as exc:
                await send(ASSISTANT_ERROR, code="invalid_request", message="The event format is invalid.", details=exc.errors(include_input=False))
                continue

            session_id = _session_id(event.session_id)
            if event.type == "session.restore":
                if not session_id:
                    await send(ASSISTANT_ERROR, code="invalid_request", message="A valid session_id is required.")
                    continue
                await send(SESSION_HISTORY, session_id=session_id, messages=conversation_sessions.messages(session_id))
                continue

            if event.type == "assistant.cancel":
                if not session_id:
                    await send(ASSISTANT_ERROR, code="invalid_request", message="A valid session_id is required.")
                    continue
                task = active.get(session_id)
                if task and not task.done():
                    task.cancel()
                continue

            if event.type != "user.message":
                await send(ASSISTANT_ERROR, code="invalid_request", message="Unsupported event type.")
                continue
            if not session_id:
                await send(ASSISTANT_ERROR, code="invalid_request", message="A valid session_id is required.")
                continue
            message = (event.message or "").strip()
            if not message:
                await send(ASSISTANT_ERROR, code="invalid_request", message="Message cannot be empty.")
                continue
            if len(message) > 4000:
                await send(ASSISTANT_ERROR, code="invalid_request", message="Messages are limited to 4,000 characters.")
                continue

            existing = active.get(session_id)
            if existing and not existing.done():
                existing.cancel()
            user_item = conversation_sessions.add(session_id, "user", message)
            request_id = str(uuid4())
            logger.info("User message accepted session=%s request=%s", session_id, request_id)
            await send(USER_ACCEPTED, session_id=session_id, request_id=request_id, message=user_item)
            task = asyncio.create_task(generate(session_id, request_id))
            active[session_id] = task

    except WebSocketDisconnect:
        pass
    except (RuntimeError, ValueError, json.JSONDecodeError):
        logger.info("WebSocket closed during event handling")
    finally:
        for task in active.values():
            if not task.done():
                task.cancel()
        if active:
            await asyncio.gather(*active.values(), return_exceptions=True)


@app.websocket("/ws/voice")
async def voice_websocket_endpoint(websocket: WebSocket) -> None:
    """Run one isolated Pipecat voice pipeline over the V2 voice socket."""
    origin = websocket.headers.get("origin")
    if origin and origin not in ALLOWED_ORIGINS:
        await websocket.close(code=1008, reason="Origin is not allowed")
        return
    if not origin:
        peer = websocket.client.host if websocket.client else ""
        if peer not in {"127.0.0.1", "::1", "localhost", "testclient"}:
            await websocket.close(code=1008, reason="Origin is required for non-local clients")
            return

    from backend.voice.pipeline import run_voice_session

    session_id = _session_id(websocket.query_params.get("session_id"))
    if not session_id:
        await websocket.close(code=1008, reason="A valid session_id is required")
        return
    await run_voice_session(websocket, session_id)


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("backend.main:app", host="127.0.0.1", port=8000, reload=False)
