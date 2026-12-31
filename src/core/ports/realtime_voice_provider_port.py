from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any, AsyncIterator, Literal, Optional


@dataclass(frozen=True)
class VoiceEvent:
    """Evento normalizado emitido por cualquier proveedor de voz conversacional."""
    type: Literal[
        "audio_delta",       # Trozo de audio para reproducir (PCM o codec acordado)
        "transcript",        # Transcripción parcial o final (del usuario o asistente)
        "speech_started",    # Interrupción del usuario (Barge-in)
        "tool_call",         # Solicitud de llamada a herramienta
        "session_created",   # Handshake inicial confirmado
        "error",             # Error del proveedor
    ]
    audio_data: Optional[bytes] = None
    text: Optional[str] = None
    role: Optional[Literal["user", "assistant"]] = None
    session_id: Optional[str] = None
    tool_call_data: Optional[dict[str, Any]] = None
    error_message: Optional[str] = None
    metadata: Optional[dict[str, Any]] = None


class RealtimeVoiceSessionPort(ABC):
    """Representa una sesión activa bidireccional (stateful) con el agente de voz."""

    @abstractmethod
    async def send_audio(self, pcm_chunk: bytes) -> None:
        """Envía un chunk de audio del usuario al agente."""
        pass

    @abstractmethod
    async def receive_events(self) -> AsyncIterator[VoiceEvent]:
        """Escucha y entrega eventos normalizados generados por el agente."""
        pass

    @abstractmethod
    async def close(self) -> None:
        """Cierra la sesión y libera recursos subyacentes."""
        pass


class RealtimeVoiceProviderPort(ABC):
    """Fábrica para inicializar sesiones con cualquier proveedor de voz (Foundry, ElevenLabs, etc.)."""

    @abstractmethod
    async def create_session(
        self, 
        agent_id: str, 
        session_params: Optional[dict[str, Any]] = None
    ) -> RealtimeVoiceSessionPort:
        """Crea y conecta una nueva sesión con el agente de voz especificado."""
        pass
