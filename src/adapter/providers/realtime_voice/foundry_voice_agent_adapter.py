from __future__ import annotations

import asyncio
import functools
from typing import AsyncIterator, Any

from azure.ai.projects import AIProjectClient
from azure.identity import DefaultAzureCredential
from azure.ai.projects.models import (
    RealtimeServerEventError,
    RealtimeServerEventResponseAudioDelta,
    RealtimeServerEventResponseAudioTranscriptDone,
    RealtimeServerEventSessionCreated,
)

from src.core.ports.realtime_voice_provider_port import (
    RealtimeVoiceSessionPort,
    RealtimeVoiceProviderPort,
    VoiceEvent,
)


class FoundryVoiceSessionAdapter(RealtimeVoiceSessionPort):
    """Adapta la conexión realtime síncrona del SDK a la interfaz asíncrona del puerto."""

    def __init__(self, manager: Any, conn: Any, project_client: AIProjectClient) -> None:
        self._manager = manager
        self._conn = conn
        self._client = project_client
        self._closed = False

    async def send_audio(self, pcm_chunk: bytes) -> None:
        if self._closed or not pcm_chunk:
            return
        # La conexión del SDK es síncrona: se delega a un hilo.
        await asyncio.to_thread(self._conn.input_audio_buffer.append, audio=pcm_chunk)

    async def receive_events(self) -> AsyncIterator[VoiceEvent]:
        loop = asyncio.get_running_loop()
        while not self._closed:
            try:
                # timeout=1.0 levanta TimeoutError cuando no hay eventos: es normal.
                # recv() es keyword-only, por eso se usa partial.
                recv = functools.partial(self._conn.recv, timeout=1.0)
                event = await loop.run_in_executor(None, recv)
            except TimeoutError:
                continue
            except Exception as ex:
                if self._closed:
                    break
                yield VoiceEvent(type="error", error_message=str(ex))
                break

            if isinstance(event, RealtimeServerEventSessionCreated):
                yield VoiceEvent(
                    type="session_created",
                    session_id=getattr(event, "conversation_id", None),
                )
            elif isinstance(event, RealtimeServerEventResponseAudioDelta):
                yield VoiceEvent(type="audio_delta", audio_data=event.delta)
            elif isinstance(event, RealtimeServerEventResponseAudioTranscriptDone):
                yield VoiceEvent(type="transcript", text=event.transcript)
            elif getattr(event, "type", None) == "input_audio_buffer.speech_started":
                yield VoiceEvent(type="speech_started")
            elif isinstance(event, RealtimeServerEventError):
                yield VoiceEvent(type="error", error_message=event.error.message)

    async def close(self) -> None:
        if self._closed:
            return
        self._closed = True

        def _shutdown() -> None:
            # __exit__ del manager cierra el WebSocket del proveedor.
            try:
                self._manager.__exit__(None, None, None)
            finally:
                self._client.close()

        await asyncio.to_thread(_shutdown)


class FoundryVoiceProviderAdapter(RealtimeVoiceProviderPort):
    def __init__(self, endpoint: str):
        self._endpoint = endpoint

    async def create_session(self, agent_id: str) -> RealtimeVoiceSessionPort:
        def _connect() -> tuple[Any, Any, AIProjectClient]:
            client = AIProjectClient(
                endpoint=self._endpoint,
                credential=DefaultAzureCredential(),
            )
            try:
                agent = client.agents.get(agent_name=agent_id)
                if getattr(agent.versions.latest.definition, "kind", None) != "voice":
                    raise ValueError(f"Agent '{agent_id}' no es de tipo 'voice'")

                # connect() devuelve un context manager perezoso: hay que entrar
                # para abrir realmente el WebSocket con Foundry.
                manager = client.voice_agents.realtime.connect(agent_name=agent_id)
                conn = manager.__enter__()
            except Exception:
                client.close()
                raise
            return manager, conn, client

        manager, conn, client = await asyncio.to_thread(_connect)
        return FoundryVoiceSessionAdapter(manager=manager, conn=conn, project_client=client)
