from __future__ import annotations

import base64
import json
import logging
from contextlib import AsyncExitStack
from typing import Any, AsyncIterator, Optional, Union

from azure.core.credentials import AzureKeyCredential
from azure.core.credentials_async import AsyncTokenCredential
from azure.ai.voicelive.aio import connect
from azure.ai.voicelive.models import (
    AudioEchoCancellation,
    AudioInputTranscriptionOptions,
    AudioNoiseReduction,
    AzureStandardVoice,
    FunctionCallOutputItem,
    FunctionTool,
    InputAudioFormat,
    Modality,
    OutputAudioFormat,
    RequestSession,
    ServerEventType,
    ServerVad,
)

from src.core.ports.realtime_voice_provider_port import (
    RealtimeVoiceProviderPort,
    RealtimeVoiceSessionPort,
    VoiceEvent,
)

logger = logging.getLogger(__name__)

Credential = Union[AzureKeyCredential, AsyncTokenCredential]


class VoiceLiveSessionAdapter(RealtimeVoiceSessionPort):
    """Sesión Voice Live. Contrato de audio: PCM16, 24 kHz, mono."""

    SAMPLE_WIDTH_BYTES = 2

    def __init__(self, stack: AsyncExitStack, connection: Any) -> None:
        self._stack = stack
        self._conn = connection
        self._closed = False
        self._active_response = False
        self._pending = bytearray()

    async def send_audio(self, pcm_chunk: bytes) -> None:
        if not pcm_chunk or self._closed:
            return
        data = bytes(self._pending) + pcm_chunk
        self._pending.clear()
        remainder = len(data) % self.SAMPLE_WIDTH_BYTES
        if remainder:
            self._pending.extend(data[-remainder:])
            data = data[:-remainder]
        if data:
            await self._conn.input_audio_buffer.append(
                audio=base64.b64encode(data).decode("utf-8")
            )

    async def send_tool_result(self, call_id: str, result: Any) -> None:
        if self._closed:
            return
        output = result if isinstance(result, str) else json.dumps(result, ensure_ascii=False)
        await self._conn.conversation.item.create(
            item=FunctionCallOutputItem(call_id=call_id, output=output)
        )
        await self._conn.response.create()

    async def receive_events(self) -> AsyncIterator[VoiceEvent]:
        try:
            async for event in self._conn:
                normalized = await self._handle(event)
                if normalized is not None:
                    yield normalized
        except Exception as exc:
            if not self._closed:
                logger.exception("Error en streaming de Voice Live")
                yield VoiceEvent(type="error", error_message=str(exc), metadata={"fatal": True})

    async def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        try:
            await self._stack.aclose()
        except Exception as exc:
            logger.warning("Error cerrando conexión Voice Live: %r", exc)

    async def _handle(self, event: Any) -> Optional[VoiceEvent]:
        t = event.type

        if t == ServerEventType.SESSION_UPDATED:
            return VoiceEvent(type="session_created", session_id=event.session.id)

        if t == ServerEventType.RESPONSE_CREATED:
            self._active_response = True
            return None

        if t == ServerEventType.RESPONSE_DONE:
            self._active_response = False
            return None

        if t == ServerEventType.RESPONSE_AUDIO_DELTA:
            return VoiceEvent(type="audio_delta", audio_data=event.delta)

        if t == ServerEventType.RESPONSE_AUDIO_TRANSCRIPT_DONE:
            return VoiceEvent(type="transcript", role="assistant", text=event.transcript)

        if t == ServerEventType.CONVERSATION_ITEM_INPUT_AUDIO_TRANSCRIPTION_COMPLETED:
            return VoiceEvent(type="transcript", role="user", text=event.transcript)

        if t == ServerEventType.INPUT_AUDIO_BUFFER_SPEECH_STARTED:
            await self._cancel_active_response()
            return VoiceEvent(type="speech_started")

        if t == ServerEventType.RESPONSE_FUNCTION_CALL_ARGUMENTS_DONE:
            return VoiceEvent(
                type="tool_call",
                tool_call_data={
                    "call_id": event.call_id,
                    "name": event.name,
                    "arguments": event.arguments,
                },
            )

        if t == ServerEventType.ERROR:
            msg = event.error.message
            if "no active response" in msg.lower():
                logger.debug("Cancelación benigna: %s", msg)
                return None
            return VoiceEvent(type="error", error_message=msg)

        return None

    async def _cancel_active_response(self) -> None:
        """Barge-in: cancela la respuesta en curso, igual que el sample oficial."""
        if not self._active_response:
            return
        try:
            await self._conn.response.cancel()
        except Exception as exc:
            logger.debug("Cancel ignorado: %r", exc)


class VoiceLiveProviderAdapter(RealtimeVoiceProviderPort):
    def __init__(
        self,
        endpoint: str,
        credential: Credential,
        model: str,
        voice: str,
        default_instructions: str = "You are a helpful assistant.",
    ) -> None:
        self._endpoint = endpoint
        self._credential = credential
        self._model = model
        self._voice = voice
        self._default_instructions = default_instructions

    async def create_session(
        self,
        agent_id: str,
        session_params: Optional[dict[str, Any]] = None,
    ) -> RealtimeVoiceSessionPort:
        params = session_params or {}
        logger.info("Abriendo sesión Voice Live (agent_id=%s, model=%s)", agent_id, self._model)

        stack = AsyncExitStack()
        try:
            conn = await stack.enter_async_context(
                connect(endpoint=self._endpoint, credential=self._credential, model=self._model)
            )
            await conn.session.update(session=self._build_session(params))
        except Exception:
            await stack.aclose()
            raise

        return VoiceLiveSessionAdapter(stack=stack, connection=conn)

    def _build_session(self, params: dict[str, Any]) -> RequestSession:
        tools = [
            FunctionTool(name=t["name"], description=t["description"], parameters=t["parameters"])
            for t in params.get("tools", [])
        ]
        return RequestSession(
            modalities=[Modality.TEXT, Modality.AUDIO],
            instructions=params.get("instructions", self._default_instructions),
            voice=AzureStandardVoice(name=params.get("voice", self._voice)),
            input_audio_format=InputAudioFormat.PCM16,
            output_audio_format=OutputAudioFormat.PCM16,
            turn_detection=ServerVad(threshold=0.5, prefix_padding_ms=300, silence_duration_ms=500),
            input_audio_echo_cancellation=AudioEchoCancellation(),
            input_audio_noise_reduction=AudioNoiseReduction(type="azure_deep_noise_suppression"),
            input_audio_transcription=AudioInputTranscriptionOptions(model="whisper-1"),
            tools=tools or None,
            tool_choice="auto" if tools else None,
        )
