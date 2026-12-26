"""Tests simples para las herramientas del agente financiero."""

from adapter.tools.financial_tools import (
    FINANCIAL_ANALYST_TOOLS,
    calculate_ratio,
    search_financial_data,
)


def test_search_financial_data_returns_simulated_data():
    result = search_financial_data.invoke({"metric": "revenue", "period": "3mo"})

    assert result["metric"] == "revenue"
    assert result["period"] == "3mo"
    assert result["data"]["2023-01"] == 1_000_000


def test_calculate_ratio_returns_numeric_result():
    result = calculate_ratio.invoke({"numerator": 10.0, "denominator": 4.0})

    assert result == 2.5


def test_calculate_ratio_rejects_zero_denominator():
    result = calculate_ratio.invoke({"numerator": 10.0, "denominator": 0})

    assert result == {"error": "Denominator cannot be zero."}


def test_financial_analyst_tools_are_registered():
    tool_names = [tool.name for tool in FINANCIAL_ANALYST_TOOLS]

    assert tool_names == ["search_financial_data", "calculate_ratio"]
