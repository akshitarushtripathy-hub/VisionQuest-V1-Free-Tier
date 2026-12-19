from __future__ import annotations

import logging
import os
from typing import Any
from uuid import uuid4

from fastapi import WebSocket

from backend.core.sessions import conversation_sessions
from backend.core.settings import settings_store
from backend.voice.providers import (
    VoiceConfigurationError,
    create_llm_service,
    create_stt_service,
    create_tts_service,
)
from backend.voice.serializer import VisionQuestVoiceSerializer

logger = logging.getLogger("visionquest.voice")


async def run_voice_session(websocket: WebSocket, session_id: str) -> None:
    try:
        stt, stt_name, is_streaming_stt = create_stt_service()
        tts, tts_name = create_tts_service()
        llm, llm_name, llm_model = create_llm_service(settings_store.get())
    except VoiceConfigurationError as exc:
        await websocket.accept()
        await websocket.send_json({"type": "voice.error", "code": "provider_not_configured", "message": str(exc)})
        await websocket.close(code=1011)
        return
    except Exception:
        logger.exception("Could not initialize voice providers")
        await websocket.accept()
        await websocket.send_json({
            "type": "voice.error",
            "code": "provider_initialization_failed",
            "message": "A speech provider could not start. Check its optional packages and backend log.",
        })
        await websocket.close(code=1011)
        return

    # Imports are deferred so text mode remains usable if optional voice packages
    # have not yet been installed in a V1-compatible environment.
    from pipecat.audio.vad.silero import SileroVADAnalyzer
    from pipecat.audio.vad.vad_analyzer import VADParams
    from pipecat.frames.frames import (
        ErrorFrame,
        Frame,
        InterimTranscriptionFrame,
        LLMFullResponseEndFrame,
        LLMFullResponseStartFrame,
        LLMTextFrame,
        OutputTransportMessageFrame,
        TTSStartedFrame,
        TTSStoppedFrame,
        TranscriptionFrame,
        VADUserStartedSpeakingFrame,
    )
    from pipecat.pipeline.pipeline import Pipeline
    from pipecat.pipeline.worker import PipelineParams, PipelineWorker, ProcessorUnusablePolicy
    from pipecat.processors.aggregators.llm_context import LLMContext
    from pipecat.processors.aggregators.llm_response_universal import (
        LLMContextAggregatorPair,
        LLMUserAggregatorParams,
    )
    from pipecat.processors.audio.vad_processor import VADProcessor
    from pipecat.processors.frame_processor import FrameDirection, FrameProcessor
    from pipecat.transports.websocket.fastapi import FastAPIWebsocketParams, FastAPIWebsocketTransport
    from pipecat.turns.user_start import VADUserTurnStartStrategy
    from pipecat.turns.user_stop import SpeechTimeoutUserTurnStopStrategy
    from pipecat.turns.user_turn_processor import UserTurnProcessor
    from pipecat.turns.user_turn_strategies import ExternalUserTurnStrategies, UserTurnStrategies
    from pipecat.workers.runner import WorkerRunner

    async def push_event(processor: FrameProcessor, event: dict[str, Any]) -> None:
        await processor.push_frame(OutputTransportMessageFrame(message=event))

    class VoiceEventState:
        def __init__(self) -> None:
            self.turn_id = ""
            self.answer: list[str] = []
            self.last_turn_id = ""

    state = VoiceEventState()

    class VoiceEventBridge(FrameProcessor):
        def __init__(self, stage: str) -> None:
            super().__init__(name=f"visionquest-voice-{stage}-events")
            self.stage = stage

        async def process_frame(self, frame: Frame, direction: FrameDirection):
            await super().process_frame(frame, direction)
            if direction == FrameDirection.DOWNSTREAM and self.stage == "input":
                if isinstance(frame, VADUserStartedSpeakingFrame):
                    await push_event(self, {"type": "voice.state", "state": "listening"})
                elif isinstance(frame, InterimTranscriptionFrame) and frame.text.strip():
                    await push_event(self, {"type": "voice.transcript.partial", "text": frame.text})
                elif isinstance(frame, TranscriptionFrame) and frame.text.strip():
                    state.turn_id = str(uuid4())
                    state.last_turn_id = state.turn_id
                    user_item = conversation_sessions.add(session_id, "user", frame.text.strip())
                    await push_event(self, {
                        "type": "user.accepted",
                        "session_id": session_id,
                        "request_id": state.turn_id,
                        "message": user_item,
                    })
                    await push_event(self, {
                        "type": "voice.transcript.partial",
                        "text": "",
                        "final": True,
                    })
            elif direction == FrameDirection.DOWNSTREAM and self.stage == "assistant":
                if isinstance(frame, LLMFullResponseStartFrame):
                    state.answer = []
                    state.turn_id = state.last_turn_id or str(uuid4())
                    await push_event(self, {
                        "type": "assistant.thinking",
                        "session_id": session_id,
                        "request_id": state.turn_id,
                    })
                    await push_event(self, {
                        "type": "assistant.model_changed",
                        "session_id": session_id,
                        "request_id": state.turn_id,
                        "provider": llm_name,
                        "model": llm_model,
                    })
                elif isinstance(frame, LLMTextFrame) and frame.text:
                    state.answer.append(frame.text)
                    await push_event(self, {
                        "type": "assistant.delta",
                        "session_id": session_id,
                        "request_id": state.turn_id,
                        "content": frame.text,
                    })
                elif isinstance(frame, LLMFullResponseEndFrame):
                    answer = "".join(state.answer).strip()
                    if answer:
                        item = conversation_sessions.add(session_id, "assistant", answer)
                        await push_event(self, {
                            "type": "assistant.message",
                            "session_id": session_id,
                            "request_id": state.turn_id,
                            "message": {**item, "provider": llm_name, "model": llm_model},
                        })
            elif direction == FrameDirection.DOWNSTREAM and self.stage == "tts":
                if isinstance(frame, TTSStartedFrame):
                    await push_event(self, {"type": "voice.state", "state": "speaking"})
                elif isinstance(frame, TTSStoppedFrame):
                    await push_event(self, {"type": "voice.state", "state": "listening"})
                    await push_event(self, {
                        "type": "assistant.ready",
                        "session_id": session_id,
                        "request_id": state.turn_id,
                    })
                elif isinstance(frame, ErrorFrame):
                    logger.error("Pipecat voice frame error: %s", frame.error)
                    await push_event(self, {
                        "type": "voice.error",
                        "code": "speech_provider_error",
                        "message": "A speech provider failed. Check its key, network connection, and backend log.",
                    })
            await self.push_frame(frame, direction)

    origin = websocket.headers.get("origin")
    params = FastAPIWebsocketParams(
        audio_in_enabled=True,
        audio_in_sample_rate=16000,
        audio_out_enabled=True,
        audio_out_sample_rate=24000,
        audio_out_channels=1,
        audio_out_auto_silence=False,
        audio_out_end_silence_secs=0,
        serializer=VisionQuestVoiceSerializer(),
        allowed_origins=[origin] if origin else [],
    )
    await websocket.accept()
    transport = FastAPIWebsocketTransport(websocket, params)

    existing = conversation_sessions.messages(session_id)
    context_messages = [{"role": item["role"], "content": item["content"]} for item in existing]
    context = LLMContext(messages=context_messages)
    context_pair = LLMContextAggregatorPair(
        context,
        user_params=LLMUserAggregatorParams(user_turn_strategies=ExternalUserTurnStrategies()),
    )
    vad = VADProcessor(
        vad_analyzer=SileroVADAnalyzer(
            params=VADParams(
                confidence=0.65,
                start_secs=0.16,
                stop_secs=0.28,
                min_volume=0.45,
            )
        )
    )
    turn_processor = UserTurnProcessor(
        user_turn_strategies=UserTurnStrategies(
            start=[VADUserTurnStartStrategy()],
            stop=[SpeechTimeoutUserTurnStopStrategy(user_speech_timeout=0.55)],
        )
    )
    input_bridge = VoiceEventBridge("input")
    assistant_bridge = VoiceEventBridge("assistant")
    tts_bridge = VoiceEventBridge("tts")
    pipeline = Pipeline([
        transport.input(),
        vad,
        stt,
        turn_processor,
        input_bridge,
        context_pair.user(),
        llm,
        assistant_bridge,
        tts,
        tts_bridge,
        transport.output(),
        context_pair.assistant(),
    ])
    worker = PipelineWorker(
        pipeline,
        params=PipelineParams(audio_in_sample_rate=16000, audio_out_sample_rate=24000),
        processor_unusable_policy=ProcessorUnusablePolicy.END,
        name="visionquest-voice-session",
    )
    runner = WorkerRunner(handle_sigint=False)
    await runner.add_workers(worker)

    @transport.event_handler("on_client_connected")
    async def on_connected(_transport, _client) -> None:
        await worker.queue_frame(OutputTransportMessageFrame(message={
            "type": "voice.ready",
            "session_id": session_id,
            "stt_provider": stt_name,
            "stt_streaming": is_streaming_stt,
            "tts_provider": tts_name,
            "llm_provider": llm_name,
            "audio_out_sample_rate": 24000,
        }))
        await worker.queue_frame(OutputTransportMessageFrame(message={"type": "voice.state", "state": "listening"}))

    @transport.event_handler("on_client_disconnected")
    async def on_disconnected(_transport, _client) -> None:
        await runner.cancel()

    @transport.event_handler("on_session_timeout")
    async def on_timeout(_transport, _client) -> None:
        await worker.queue_frame(OutputTransportMessageFrame(message={
            "type": "voice.error",
            "code": "voice_session_timeout",
            "message": "The voice session timed out. Disconnect and start again.",
        }))
        await runner.cancel()

    logger.info(
        "Voice session started session=%s stt=%s streaming=%s tts=%s llm=%s",
        session_id,
        stt_name,
        is_streaming_stt,
        tts_name,
        llm_name,
    )
    try:
        await runner.run()
    except Exception:
        logger.exception("Pipecat voice session failed")
        try:
            await websocket.send_json({
                "type": "voice.error",
                "code": "voice_session_failed",
                "message": "The voice pipeline stopped unexpectedly. Check the backend log and provider settings.",
            })
        except Exception:
            pass
    finally:
        logger.info("Voice session stopped session=%s", session_id)
