"""Tests simples de la resolución de agentes y proveedores de voz."""

import asyncio
from unittest.mock import AsyncMock, Mock, patch

import pytest

from src.adapter.agent.eleven_labs_voice_agent_adapter import (
    ElevenLabsVoiceProviderAdapter,
)
from src.adapter.agent.foundry_voice_agent_adapter import FoundryVoiceProviderAdapter
from src.adapter.agent.langchain_agent_adapter import LangChainAgentAdapter
from src.config.dependency_container import DependenciesContainer
from adapter.tools.financial_tools import FINANCIAL_ANALYST_TOOLS


def test_elevenlabs_provider_requires_api_key(monkeypatch):
    monkeypatch.delenv("ELEVENLABS_API_KEY", raising=False)
    container = DependenciesContainer()

    with pytest.raises(ValueError, match="ELEVENLABS_API_KEY"):
        container.get_voice_provider("elevenlabs")


def test_foundry_provider_requires_endpoint(monkeypatch):
    monkeypatch.delenv("FOUNDRY_PROJECT_ENDPOINT", raising=False)
    monkeypatch.delenv("PROJECT_ENDPOINT", raising=False)
    container = DependenciesContainer()

    with pytest.raises(ValueError, match="FOUNDRY_PROJECT_ENDPOINT"):
        container.get_voice_provider("foundry")


def test_voice_provider_is_created_and_cached(monkeypatch):
    monkeypatch.setenv("ELEVENLABS_API_KEY", "test-key")
    container = DependenciesContainer()

    first = container.get_voice_provider("elevenlabs")
    second = container.get_voice_provider("ELEVENLABS")

    assert isinstance(first, ElevenLabsVoiceProviderAdapter)
    assert first is second


def test_foundry_provider_accepts_project_endpoint_fallback(monkeypatch):
    monkeypatch.delenv("FOUNDRY_PROJECT_ENDPOINT", raising=False)
    monkeypatch.setenv("PROJECT_ENDPOINT", "https://example.test")
    container = DependenciesContainer()

    provider = container.get_voice_provider("foundry")

    assert isinstance(provider, FoundryVoiceProviderAdapter)


def test_unknown_voice_provider_is_rejected():
    container = DependenciesContainer()

    with pytest.raises(ValueError, match="no soportado"):
        container.get_voice_provider("otro-proveedor")


def test_get_agent_1_builds_financial_analyst_agent():
    container = DependenciesContainer()
    container.get_llm_provider = Mock()
    container.get_stm = Mock()
    create_agent = AsyncMock(return_value="compiled-graph")

    with patch.object(LangChainAgentAdapter, "create_agent", new=create_agent):
        agent = asyncio.run(container.get_agent_1())
        cached_agent = asyncio.run(container.get_agent_1())

    assert isinstance(agent, LangChainAgentAdapter)
    assert cached_agent is agent
    assert agent.agent_name == "agent-financial-analyst"
    assert agent.llm_id == "us.anthropic.claude-sonnet-4-5-20250929-v1:0"
    assert agent.tools == FINANCIAL_ANALYST_TOOLS
    assert "analista" in agent.system_prompt.lower()
    create_agent.assert_awaited_once()
