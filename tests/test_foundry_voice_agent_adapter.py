"""Tests simples del adaptador de agente de voz de Azure AI Foundry."""

import asyncio
from unittest.mock import MagicMock, Mock, patch

import pytest

from src.adapter.agent import foundry_voice_agent_adapter as foundry


def build_session(conn=None):
    return foundry.FoundryVoiceSessionAdapter(
        manager=Mock(),
        conn=conn or Mock(),
        project_client=Mock(),
    )


async def collect_events(session):
    return [event async for event in session.receive_events()]


def test_send_audio_forwards_chunk_to_provider():
    conn = Mock()
    session = build_session(conn)

    asyncio.run(session.send_audio(b"\x01\x02"))

    conn.input_audio_buffer.append.assert_called_once_with(audio=b"\x01\x02")


def test_send_audio_ignores_empty_chunks_and_closed_sessions():
    conn = Mock()
    session = build_session(conn)

    asyncio.run(session.send_audio(b""))
    session._closed = True
    asyncio.run(session.send_audio(b"\x01\x02"))

    conn.input_audio_buffer.append.assert_not_called()


def test_close_is_idempotent():
    manager = MagicMock()
    client = Mock()
    session = foundry.FoundryVoiceSessionAdapter(manager, Mock(), client)

    asyncio.run(session.close())
    asyncio.run(session.close())

    manager.__exit__.assert_called_once_with(None, None, None)
    client.close.assert_called_once()


def test_receive_events_reports_provider_errors():
    conn = Mock()
    conn.recv.side_effect = RuntimeError("socket down")
    session = build_session(conn)

    events = asyncio.run(collect_events(session))

    assert len(events) == 1
    assert events[0].type == "error"
    assert "socket down" in events[0].error_message


def test_provider_create_session_connects_voice_agent():
    client = MagicMock()
    agent = Mock()
    agent.versions.latest.definition.kind = "voice"
    client.agents.get.return_value = agent
    manager = MagicMock()
    connection = Mock()
    manager.__enter__.return_value = connection
    client.voice_agents.realtime.connect.return_value = manager

    with (
        patch.object(foundry, "AIProjectClient", return_value=client),
        patch.object(foundry, "DefaultAzureCredential"),
    ):
        provider = foundry.FoundryVoiceProviderAdapter("https://example.test")
        session = asyncio.run(provider.create_session("agent-1"))

    assert isinstance(session, foundry.FoundryVoiceSessionAdapter)
    assert session._conn is connection
    client.agents.get.assert_called_once_with(agent_name="agent-1")
    client.voice_agents.realtime.connect.assert_called_once_with(agent_name="agent-1")


def test_provider_create_session_rejects_non_voice_agent():
    client = MagicMock()
    agent = Mock()
    agent.versions.latest.definition.kind = "prompt"
    client.agents.get.return_value = agent

    with (
        patch.object(foundry, "AIProjectClient", return_value=client),
        patch.object(foundry, "DefaultAzureCredential"),
    ):
        provider = foundry.FoundryVoiceProviderAdapter("https://example.test")
        with pytest.raises(ValueError, match="no es de tipo 'voice'"):
            asyncio.run(provider.create_session("agent-1"))

    client.close.assert_called_once()
