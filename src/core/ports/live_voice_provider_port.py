from __future__ import annotations
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import AsyncIterator, Literal, Optional

@dataclass(frozen=True)
class VoiceEvent:
    type: Literal["audio_delta", "transcript", "speech_started", "session_created", "error"]
    audio_data: Optional[bytes] = None
    text: Optional[str] = None
    session_id: Optional[str] = None
    error_message: Optional[str] = None

class VoiceAgentSessionPort(ABC):
    """Representa una sesión activa bidireccional con el proveedor de voz."""
    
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

class VoiceAgentProviderPort(ABC):
    """Fábrica/Puerto para crear sesiones con cualquier proveedor (Foundry, ElevenLabs, etc.)."""
    
    @abstractmethod
    async def create_session(self, agent_id: str) -> VoiceAgentSessionPort:
        pass
