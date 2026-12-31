from __future__ import annotations

import asyncio
import base64
import json
import logging
from typing import Any, AsyncIterator, Optional

import websockets
from websockets.client import WebSocketClientProtocol
from websockets.protocol import State

from src.core.ports.realtime_voice_provider_port import (
    RealtimeVoiceProviderPort,
    RealtimeVoiceSessionPort,
    VoiceEvent,
)

logger = logging.getLogger(__name__)


class ElevenLabsVoiceSessionAdapter(RealtimeVoiceSessionPort):
    """Adaptador de sesión sobre el WebSocket de ElevenLabs Conversational AI."""

    def __init__(self, ws: WebSocketClientProtocol):
        self._ws = ws
        self._closed = False

    def _is_open(self) -> bool:
        """Indica si la conexión WebSocket sigue abierta."""
        return not self._closed and self._ws.state is State.OPEN

    async def send_audio(self, pcm_chunk: bytes) -> None:
        """Codifica el chunk PCM16 a Base64 y lo envía en el formato esperado por ElevenLabs."""
        if not self._is_open():
            return

        b64_audio = base64.b64encode(pcm_chunk).decode("utf-8")
        payload = json.dumps({"user_audio_chunk": b64_audio})
        try:
            await self._ws.send(payload)
        except Exception as exc:
            logger.error("Error al enviar audio a ElevenLabs: %r", exc)

    async def receive_events(self) -> AsyncIterator[VoiceEvent]:
        """Recibe tramas JSON de ElevenLabs y las transforma en VoiceEvent normalizados."""
        try:
            async for raw_message in self._ws:
                if isinstance(raw_message, bytes):
                    continue

                try:
                    data = json.loads(raw_message)
                except json.JSONDecodeError:
                    continue

                msg_type = data.get("type")

                # 1. Sesión Iniciada
                if msg_type == "conversation_initiation_metadata":
                    conv_data = data.get("conversation_initiation_metadata_event", {})
                    yield VoiceEvent(
                        type="session_created",
                        session_id=conv_data.get("conversation_id"),
                        metadata=conv_data,
                    )

                # 2. Chunk de Audio de respuesta
                elif msg_type == "audio":
                    audio_b64 = data.get("audio_event", {}).get("audio_base_64")
                    if audio_b64:
                        raw_pcm = base64.b64decode(audio_b64)
                        yield VoiceEvent(type="audio_delta", audio_data=raw_pcm)

                # 3. Transcripción del Asistente
                elif msg_type == "agent_response":
                    agent_text = data.get("agent_response_event", {}).get("agent_response")
                    if agent_text:
                        yield VoiceEvent(
                            type="transcript",
                            role="assistant",
                            text=agent_text,
                        )

                # 4. Transcripción del Usuario (STT)
                elif msg_type == "user_transcript":
                    user_text = data.get("user_transcription_event", {}).get("user_transcript")
                    if user_text:
                        yield VoiceEvent(
                            type="transcript",
                            role="user",
                            text=user_text,
                        )

                # 5. Interrupción (Barge-in)
                elif msg_type == "interruption":
                    yield VoiceEvent(type="speech_started")

                # 6. Llamada a herramientas (Tool Calling)
                elif msg_type == "client_tool_call":
                    tool_data = data.get("client_tool_call", {})
                    yield VoiceEvent(
                        type="tool_call",
                        tool_call_data=tool_data,
                    )

                # 7. Errores reportados por la plataforma
                elif msg_type == "error":
                    yield VoiceEvent(
                        type="error",
                        error_message=data.get("message", "Error desconocido de ElevenLabs"),
                    )

        except websockets.ConnectionClosed:
            logger.info("Conexión WebSocket con ElevenLabs terminada.")
        except Exception as exc:
            yield VoiceEvent(type="error", error_message=str(exc))

    async def close(self) -> None:
        """Cierra el WebSocket de forma segura."""
        self._closed = True
        if self._ws.state is State.OPEN:
            await self._ws.close()


class ElevenLabsVoiceProviderAdapter(RealtimeVoiceProviderPort):
    """Fábrica para instanciar sesiones WebSocket con ElevenLabs."""

    BASE_WS_URL = "wss://api.elevenlabs.io/v1/convai/conversation"

    def __init__(self, api_key: str):
        self._api_key = api_key

    async def create_session(
        self,
        agent_id: str,
        session_params: Optional[dict[str, Any]] = None,
    ) -> RealtimeVoiceSessionPort:
        url = f"{self.BASE_WS_URL}?agent_id={agent_id}"
        headers = {"xi-api-key": self._api_key}

        # Conexión asíncrona directa mediante el protocolo WebSocket de ElevenLabs
        ws = await websockets.connect(url, additional_headers=headers)
        return ElevenLabsVoiceSessionAdapter(ws=ws)
