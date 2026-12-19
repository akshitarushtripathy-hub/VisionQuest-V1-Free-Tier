from __future__ import annotations

import json

from pipecat.frames.frames import (
    AudioRawFrame,
    Frame,
    InputAudioRawFrame,
    InputTransportMessageFrame,
    InterruptionFrame,
    OutputTransportMessageFrame,
)
from pipecat.serializers.base_serializer import FrameSerializer


class VisionQuestVoiceSerializer(FrameSerializer):
    """PCM16 mono audio in binary frames and small JSON events in text frames."""

    async def serialize(self, frame: Frame) -> list[str | bytes]:
        if isinstance(frame, AudioRawFrame):
            return [frame.audio] if frame.audio else []
        if isinstance(frame, OutputTransportMessageFrame):
            return [json.dumps(frame.message, separators=(",", ":"))]
        if isinstance(frame, InterruptionFrame):
            return [json.dumps({"type": "voice.interrupted"})]
        return []

    async def deserialize(self, data: str | bytes) -> Frame | None:
        if isinstance(data, bytes):
            if not data or len(data) > 256_000:
                return None
            return InputAudioRawFrame(audio=data, sample_rate=16000, num_channels=1)
        try:
            event = json.loads(data)
        except json.JSONDecodeError:
            return None
        if not isinstance(event, dict) or event.get("type") not in {
            "voice.start",
            "voice.mute",
            "voice.unmute",
            "voice.disconnect",
        }:
            return None
        return InputTransportMessageFrame(message=event)
