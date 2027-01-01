import asyncio
import base64
import binascii
import contextlib
import json
import logging
from typing import Annotated, Callable

from fastapi import APIRouter, Depends, Query, WebSocket, WebSocketDisconnect

#from src.adapter.ws.session import VoiceSession
#from src.config.dependency_container import get_voice_client_factory, get_voice_provider
from src.config.dependency_container import get_voice_provider_resolver
from src.core.ports.realtime_voice_provider_port import (
    RealtimeVoiceProviderPort,
    RealtimeVoiceSessionPort,
)
#from src.core.ports.voice_client_port import VoiceClientFactory

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/ws", tags=["voice"])


@router.websocket("/voice/{agent_id}")
async def voice_websocket_endpoint(
    websocket: WebSocket,
    agent_id: str,
    provider_name: Annotated[str, Query(alias="provider")] = "foundry",
    get_provider: Callable[[str], RealtimeVoiceProviderPort] = Depends(get_voice_provider_resolver),
) -> None:
    await websocket.accept()

    # 1. Resolver el adaptador según la elección del cliente
    try:
        provider: RealtimeVoiceProviderPort = get_provider(provider_name)
        session: RealtimeVoiceSessionPort = await provider.create_session(agent_id=agent_id)
    except Exception as exc:
        # El frame de cierre WebSocket admite como máximo 123 bytes de reason.
        await websocket.close(code=1011, reason=f"Fallo al inicializar: {str(exc)}"[:120])
        return

    await websocket.send_json({
        "type": "ready",
        "agent_id": agent_id,
        "provider": provider_name
    })

    # Corrutina A: Cliente Web -> Agente
    async def client_to_agent() -> None:
        try:
            while True:
                message = await websocket.receive()
                if message.get("type") == "websocket.disconnect":
                    break
                if audio := message.get("bytes"):
                    await session.send_audio(audio)
        except WebSocketDisconnect:
            pass

    # Corrutina B: Agente -> Cliente Web
    async def agent_to_client() -> None:
        try:
            async for event in session.receive_events():
                if event.type == "audio_delta" and event.audio_data:
                    await websocket.send_bytes(event.audio_data)
                elif event.type == "transcript":
                    await websocket.send_json(
                        {"type": "transcript", "role": "assistant", "text": event.text}
                    )
                elif event.type == "speech_started":
                    # Barge-in: notifica al frontend para cortar reproducción local
                    await websocket.send_json({"type": "interrupted"})
                elif event.type == "error":
                    await websocket.send_json({"type": "error", "message": event.error_message})
        except WebSocketDisconnect:
            pass
        except Exception:
            logger.exception("Error en el downstream de voz")

    # Ejecución bidireccional continua: si una dirección termina, se cierra la otra
    tasks = [
        asyncio.create_task(client_to_agent(), name="ws-client-to-agent"),
        asyncio.create_task(agent_to_client(), name="ws-agent-to-client"),
    ]
    try:
        done, pending = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        for task in pending:
            task.cancel()
        await asyncio.gather(*pending, return_exceptions=True)
        for task in done:
            if not task.cancelled() and (exc := task.exception()):
                if not isinstance(exc, WebSocketDisconnect):
                    logger.error("Sesión de voz terminó con error: %r", exc)
    finally:
        with contextlib.suppress(Exception):
            await session.close()
        with contextlib.suppress(Exception):
            await websocket.close()


def _origin_allowed(websocket: WebSocket) -> bool:
    """Valida el header Origin si hay una allowlist configurada."""
    import os

    allowed = os.getenv("WS_ALLOWED_ORIGINS", "").strip()
    if not allowed:
        return True

    origins = {origin.strip() for origin in allowed.split(",") if origin.strip()}
    origin = websocket.headers.get("origin")
    return origin in origins
