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


# --- fees and sizing -------------------------------------------------------
from bot.scanner.edge_calculator import bundle_shares, taker_fee_per_share


def test_taker_fee_formula():
    # docs.polymarket.com/builders/fees: rate * p * (1 - p) with exponent 1
    assert taker_fee_per_share(0.5, fee_rate=0.05, fee_exponent=1) == pytest.approx(0.0125)
    assert taker_fee_per_share(0.5, fee_rate=0.0) == 0.0


def test_fees_can_kill_an_edge():
    # 2 cents of gross edge on a 5% fee market is eaten by fees
    no_fee = evaluate_opportunity(0.49, 0.49, min_edge_gross=0.01, min_edge_net=0.005)
    with_fee = evaluate_opportunity(0.49, 0.49, min_edge_gross=0.01, min_edge_net=0.005, fee_rate=0.05)
    assert no_fee is not None
    assert with_fee is None


def test_bundle_shares_equal_and_within_budget():
    shares = bundle_shares(50, 0.30, 0.65, fees_per_bundle=0.0)
    assert shares == 52.63
    assert shares * (0.30 + 0.65) <= 50
