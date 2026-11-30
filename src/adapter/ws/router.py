import asyncio
import base64
import binascii
import contextlib
import json
import logging
from typing import Annotated

from fastapi import APIRouter, Depends, WebSocket, WebSocketDisconnect

from src.adapter.ws.session import VoiceSession
from src.config.dependency_container import get_voice_client_factory, get_voice_provider
from src.core.ports.live_voice_provider_port import (
    VoiceAgentProviderPort,
    VoiceAgentSessionPort,
)
from src.core.ports.voice_client_port import VoiceClientFactory

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/ws", tags=["voice"])


@router.websocket("/voice")
async def voice_socket(
    websocket: WebSocket,
    client_factory: Annotated[VoiceClientFactory, Depends(get_voice_client_factory)],
) -> None:
    if not _origin_allowed(websocket):
        await websocket.close(code=1008)
        return

    await websocket.accept()
    try:
        await VoiceSession(websocket, client_factory()).run()
    except WebSocketDisconnect:
        pass
    except Exception:
        logger.exception("Voice session failed")
        await websocket.close(code=1011)


@router.websocket("/voice/{agent_id}")
async def voice_websocket_endpoint(
    websocket: WebSocket,
    agent_id: str,
    provider: Annotated[VoiceAgentProviderPort, Depends(get_voice_provider)],
) -> None:
    await websocket.accept()

    # 1. Creamos la sesión usando el puerto inyectado
    try:
        session: VoiceAgentSessionPort = await provider.create_session(agent_id=agent_id)
    except Exception:
        logger.exception("No se pudo crear la sesión de voz para el agente %r", agent_id)
        await websocket.close(code=1011, reason="voice session failed")
        return

    await websocket.send_json({"type": "ready", "agent_id": agent_id})

    async def handle_text(text: str) -> None:
        """Protocolo de control por texto (útil para Postman/cURL).

        - {"type": "ping"}                          -> {"type": "pong"}
        - {"type": "audio", "data": "<base64>"}     -> envía PCM16 al agente
        """
        try:
            payload = json.loads(text)
        except json.JSONDecodeError:
            logger.warning("Mensaje de texto ignorado (no es JSON): %r", text[:120])
            return
        if not isinstance(payload, dict):
            return

        match payload.get("type"):
            case "ping":
                await websocket.send_json({"type": "pong"})
            case "audio":
                data = payload.get("data") or payload.get("audio_base64") or ""
                try:
                    pcm = base64.b64decode(data, validate=True)
                except (binascii.Error, ValueError):
                    await websocket.send_json(
                        {"type": "error", "message": "audio base64 inválido"}
                    )
                    return
                if pcm:
                    await session.send_audio(pcm)
            case _:
                logger.debug("Tipo de mensaje de texto no soportado: %r", payload.get("type"))

    # Corrutina A: Cliente Web -> Agente
    async def client_to_agent() -> None:
        try:
            while True:
                message = await websocket.receive()
                if message.get("type") == "websocket.disconnect":
                    break
                if audio := message.get("bytes"):
                    await session.send_audio(audio)
                elif (text := message.get("text")) is not None:
                    await handle_text(text)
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
