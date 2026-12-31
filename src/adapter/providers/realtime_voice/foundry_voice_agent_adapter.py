from __future__ import annotations

import base64
import binascii
import json
import logging
from collections.abc import AsyncIterator, Mapping
from typing import TYPE_CHECKING, Any, Optional

from azure.ai.projects.models import RealtimeServerEventType
from src.core.ports.realtime_voice_provider_port import (
    RealtimeVoiceProviderPort,
    RealtimeVoiceSessionPort,
    VoiceEvent,
)

if TYPE_CHECKING:
    from azure.ai.projects.aio import AIProjectClient
    from azure.ai.projects.aio.operations import (
        AsyncRealtimeConnection,
        AsyncRealtimeConnectionManager,
    )

logger = logging.getLogger(__name__)

_AUDIO_DELTA = RealtimeServerEventType.RESPONSE_OUTPUT_AUDIO_DELTA.value
_ASSISTANT_TRANSCRIPT_DONE = RealtimeServerEventType.RESPONSE_OUTPUT_AUDIO_TRANSCRIPT_DONE.value
_USER_TRANSCRIPT_DONE = RealtimeServerEventType.CONVERSATION_ITEM_INPUT_AUDIO_TRANSCRIPTION_COMPLETED.value
_SPEECH_STARTED = RealtimeServerEventType.INPUT_AUDIO_BUFFER_SPEECH_STARTED.value
_TOOL_CALL_DONE = RealtimeServerEventType.RESPONSE_FUNCTION_CALL_ARGUMENTS_DONE.value
_SESSION_CREATED = RealtimeServerEventType.SESSION_CREATED.value
_ERROR = RealtimeServerEventType.ERROR.value


class FoundryVoiceSessionAdapter(RealtimeVoiceSessionPort):
    SAMPLE_WIDTH_BYTES = 2

    def __init__(
        self,
        manager: AsyncRealtimeConnectionManager,
        connection: AsyncRealtimeConnection,
    ) -> None:
        self._manager = manager
        self._conn = connection
        self._closed = False
        self._pending_audio_buffer = bytearray()

    async def send_audio(self, pcm_chunk: bytes) -> None:
        if not pcm_chunk or self._closed:
            return

        if self._pending_audio_buffer:
            pcm_chunk = bytes(self._pending_audio_buffer) + pcm_chunk
            self._pending_audio_buffer.clear()

        remainder = len(pcm_chunk) % self.SAMPLE_WIDTH_BYTES
        if remainder:
            self._pending_audio_buffer.extend(pcm_chunk[-remainder:])
            pcm_chunk = pcm_chunk[:-remainder]

        if pcm_chunk:
            await self._conn.input_audio_buffer.append(audio=pcm_chunk)

    async def send_tool_result(self, call_id: str, result: Any) -> None:
        if self._closed:
            return
        output = result if isinstance(result, str) else json.dumps(result, ensure_ascii=False)
        await self._conn.conversation.item.create(
            item={
                "type": "function_call_output",
                "call_id": call_id,
                "output": output,
            }
        )
        await self._conn.response.create()

    async def receive_events(self) -> AsyncIterator[VoiceEvent]:
        try:
            async for event in self._conn:
                normalized = self._normalize_event(event)
                if normalized is not None:
                    yield normalized
        except Exception as exc:
            if not self._closed:
                logger.error("Error en streaming de Foundry: %r", exc)
                yield VoiceEvent(type="error", error_message=str(exc))

    async def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        try:
            await self._manager.__aexit__(None, None, None)
        except Exception as exc:
            logger.warning("Error cerrando conexión Foundry: %r", exc)

    def _normalize_event(self, event: Any) -> Optional[VoiceEvent]:
        raw_type = self._get(event, "type")
        event_type = str(getattr(raw_type, "value", raw_type) or "")

        if event_type == _SESSION_CREATED:
            return VoiceEvent(type="session_created", session_id=self._get(event, "conversation_id"))

        if event_type == _AUDIO_DELTA:
            audio = self._decode_audio(self._get(event, "delta"))
            return VoiceEvent(type="audio_delta", audio_data=audio) if audio else None

        if event_type == _ASSISTANT_TRANSCRIPT_DONE:
            return VoiceEvent(type="transcript", role="assistant", text=self._get(event, "transcript"))

        if event_type == _USER_TRANSCRIPT_DONE:
            return VoiceEvent(type="transcript", role="user", text=self._get(event, "transcript"))

        if event_type == _SPEECH_STARTED:
            return VoiceEvent(type="speech_started")

        if event_type == _TOOL_CALL_DONE:
            return VoiceEvent(
                type="tool_call",
                tool_call_data={
                    "call_id": self._get(event, "call_id"),
                    "name": self._get(event, "name"),
                    "arguments": self._get(event, "arguments"),
                },
            )

        if event_type == _ERROR:
            err = self._get(event, "error")
            return VoiceEvent(type="error", error_message=self._get(err, "message", "Error Foundry"))

        return None

    @staticmethod
    def _get(source: Any, key: str, default: Any = None) -> Any:
        if source is None:
            return default
        return source.get(key, default) if isinstance(source, Mapping) else getattr(source, key, default)

    @staticmethod
    def _decode_audio(value: Any) -> Optional[bytes]:
        if isinstance(value, (bytes, bytearray, memoryview)):
            return bytes(value)
        if isinstance(value, str):
            try:
                return base64.b64decode(value)
            except (binascii.Error, ValueError):
                return None
        return None


class FoundryVoiceProviderAdapter(RealtimeVoiceProviderPort):
    """Recibe el AIProjectClient compartido desde el DependenciesContainer."""

    def __init__(self, project_client: AIProjectClient) -> None:
        self._client = project_client

    async def create_session(
        self,
        agent_id: str,
        session_params: Optional[dict[str, Any]] = None,
    ) -> RealtimeVoiceSessionPort:
        manager = self._client.voice_agents.realtime.connect(agent_name=agent_id)
        connection = await manager.__aenter__()
        return FoundryVoiceSessionAdapter(manager=manager, connection=connection)
