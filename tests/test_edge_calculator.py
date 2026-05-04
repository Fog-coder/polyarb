import pytest
from bot.scanner.edge_calculator import calc_edge, evaluate_opportunity


def test_calc_edge_basic():
    result = calc_edge(0.45, 0.50)
    assert result["bundle_cost"] == 0.95
    assert result["edge_gross"] == 0.05
    assert result["edge_net"] > 0
    assert result["is_profitable_gross"] is True
    assert result["is_profitable_net"] is True


def test_calc_edge_no_profit():
    result = calc_edge(0.60, 0.50)
    assert result["bundle_cost"] == 1.10
    assert result["edge_gross"] == -0.10
    assert result["is_profitable_gross"] is False


def test_evaluate_opportunity_valid():
    result = evaluate_opportunity(0.45, 0.50, min_edge_gross=0.02, min_edge_net=0.01)
    assert result is not None
    assert "edge_gross" in result


def test_evaluate_opportunity_below_threshold():
    result = evaluate_opportunity(0.48, 0.50, min_edge_gross=0.05, min_edge_net=0.03)
    assert result is None


def test_evaluate_opportunity_none():
    result = evaluate_opportunity(None, 0.50, min_edge_gross=0.02, min_edge_net=0.01)
    assert result is None
