"""Tests simples del agente de análisis basado en LangGraph."""

import asyncio
from unittest.mock import AsyncMock, Mock

from langchain_core.messages import AIMessage, HumanMessage

from src.adapter.agent.langchain_agent_adapter import LangChainAgentAdapter
from adapter.tools.financial_tools import FINANCIAL_ANALYST_TOOLS


class FakeGraph:
    def __init__(self, result):
        self.result = result
        self.calls = []

    async def ainvoke(self, state, config=None):
        self.calls.append((state, config))
        return self.result


def build_adapter(tools=None):
    llm_provider = Mock()
    stm_provider = Mock()
    stm_provider.get_state_manager = AsyncMock(return_value=None)
    return LangChainAgentAdapter(
        agent_name="agent-financial-analyst",
        llm_provider=llm_provider,
        llm_id="test-model",
        stm_provider=stm_provider,
        system_prompt="Eres un analista financiero.",
        tools=tools,
    )


def test_create_agent_without_tools():
    adapter = build_adapter()
    llm = adapter.llm_provider.get_llm.return_value

    graph = asyncio.run(adapter.create_agent())

    adapter.llm_provider.get_llm.assert_called_once_with("test-model")
    llm.bind_tools.assert_not_called()
    assert graph is adapter.agent_graph_compiled


def test_create_agent_binds_financial_tools():
    adapter = build_adapter(tools=FINANCIAL_ANALYST_TOOLS)
    llm = adapter.llm_provider.get_llm.return_value

    asyncio.run(adapter.create_agent())

    llm.bind_tools.assert_called_once_with(FINANCIAL_ANALYST_TOOLS)
    assert adapter.agent_graph_compiled is not None


def test_process_message_returns_last_agent_message():
    adapter = build_adapter()
    fake_graph = FakeGraph(
        {"messages": [HumanMessage(content="¿Cómo va la empresa?"), AIMessage(content="Va bien.")]}
    )
    adapter.agent_graph_compiled = fake_graph

    result = asyncio.run(adapter.process_message("¿Cómo va la empresa?", "user-1", "thread-1"))

    assert result == {"response": "Va bien."}
    state, config = fake_graph.calls[0]
    assert isinstance(state["messages"][0], HumanMessage)
    assert config["configurable"] == {"user_id": "user-1", "thread_id": "thread-1"}


def test_process_message_extracts_text_blocks():
    adapter = build_adapter()
    adapter.agent_graph_compiled = FakeGraph(
        {"messages": [AIMessage(content=[{"type": "text", "text": "Respuesta en bloques."}])]}
    )

    result = asyncio.run(adapter.process_message("Hola", "user-1", "thread-1"))

    assert result == {"response": "Respuesta en bloques."}


def test_process_message_without_messages_returns_fallback():
    adapter = build_adapter()
    adapter.agent_graph_compiled = FakeGraph({"messages": []})

    result = asyncio.run(adapter.process_message("Hola", "user-1", "thread-1"))

    assert result == {"response": "No response generated"}


def test_extract_text_supports_strings_and_blocks():
    assert LangChainAgentAdapter._extract_text("texto") == "texto"
    assert (
        LangChainAgentAdapter._extract_text(
            ["uno", {"type": "text", "text": "dos"}, {"type": "tool_use"}]
        )
        == "uno\ndos"
    )
