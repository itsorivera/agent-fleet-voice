"""Tests simples del adaptador de agente de voz de ElevenLabs."""

import asyncio
import base64
import json
from unittest.mock import AsyncMock, patch

from websockets.protocol import State

from src.adapter.agent.eleven_labs_voice_agent_adapter import (
    ElevenLabsVoiceProviderAdapter,
    ElevenLabsVoiceSessionAdapter,
)


class FakeWebSocket:
    def __init__(self, messages=()):
        self.messages = list(messages)
        self.sent = []
        self.closed = False
        self.state = State.OPEN

    async def send(self, payload):
        self.sent.append(payload)

    async def close(self):
        self.closed = True
        self.state = State.CLOSED

    def __aiter__(self):
        async def iterator():
            for message in self.messages:
                yield message

        return iterator()


async def collect_events(session):
    return [event async for event in session.receive_events()]


def test_send_audio_encodes_pcm_as_base64():
    ws = FakeWebSocket()
    session = ElevenLabsVoiceSessionAdapter(ws)

    asyncio.run(session.send_audio(b"\x01\x02\x03"))

    payload = json.loads(ws.sent[0])
    assert payload == {
        "user_audio_chunk": base64.b64encode(b"\x01\x02\x03").decode("utf-8")
    }


def test_send_audio_is_ignored_when_socket_is_closed():
    ws = FakeWebSocket()
    ws.state = State.CLOSED
    session = ElevenLabsVoiceSessionAdapter(ws)

    asyncio.run(session.send_audio(b"\x01\x02"))

    assert ws.sent == []


def test_receive_events_normalizes_vendor_messages():
    messages = [
        json.dumps(
            {
                "type": "conversation_initiation_metadata",
                "conversation_initiation_metadata_event": {"conversation_id": "conv-1"},
            }
        ),
        json.dumps(
            {
                "type": "audio",
                "audio_event": {"audio_base_64": base64.b64encode(b"pcm").decode()},
            }
        ),
        json.dumps(
            {
                "type": "agent_response",
                "agent_response_event": {"agent_response": "Hola"},
            }
        ),
        json.dumps(
            {
                "type": "user_transcript",
                "user_transcription_event": {"user_transcript": "Buenas"},
            }
        ),
        json.dumps({"type": "interruption"}),
        json.dumps(
            {
                "type": "client_tool_call",
                "client_tool_call": {"tool_name": "search", "parameters": {}},
            }
        ),
        json.dumps({"type": "error", "message": "algo falló"}),
    ]
    session = ElevenLabsVoiceSessionAdapter(FakeWebSocket(messages))

    events = asyncio.run(collect_events(session))

    assert [event.type for event in events] == [
        "session_created",
        "audio_delta",
        "transcript",
        "transcript",
        "speech_started",
        "tool_call",
        "error",
    ]
    assert events[0].session_id == "conv-1"
    assert events[1].audio_data == b"pcm"
    assert events[2].role == "assistant"
    assert events[2].text == "Hola"
    assert events[3].role == "user"
    assert events[3].text == "Buenas"
    assert events[5].tool_call_data == {"tool_name": "search", "parameters": {}}
    assert events[6].error_message == "algo falló"


def test_receive_events_ignores_invalid_and_binary_messages():
    session = ElevenLabsVoiceSessionAdapter(
        FakeWebSocket([b"binario", "{no-es-json"])
    )

    events = asyncio.run(collect_events(session))

    assert events == []


def test_provider_create_session_uses_authenticated_url():
    ws = FakeWebSocket()
    provider = ElevenLabsVoiceProviderAdapter(api_key="secret-key")

    with patch(
        "src.adapter.agent.eleven_labs_voice_agent_adapter.websockets.connect",
        new=AsyncMock(return_value=ws),
    ) as connect:
        session = asyncio.run(provider.create_session("agent-123"))

    connect.assert_awaited_once_with(
        "wss://api.elevenlabs.io/v1/convai/conversation?agent_id=agent-123",
        additional_headers={"xi-api-key": "secret-key"},
    )
    assert isinstance(session, ElevenLabsVoiceSessionAdapter)
