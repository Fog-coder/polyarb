from bot.execution_engine.bundle_executor import BundleExecutor
from bot.execution_engine.order_manager import OrderManager

YES, NO = "yes_token", "no_token"


def make_om(books):
    return OrderManager(simulation=True, book_fetcher=lambda token_id: books[token_id])


def book(ask_price, ask_size):
    return {"asks": [{"price": str(ask_price), "size": str(ask_size)}], "bids": []}


def opp(shares=50):
    return {"token_yes_id": YES, "token_no_id": NO, "yes_ask": 0.45, "no_ask": 0.50, "shares": shares}


def test_both_legs_fill_with_same_size():
    om = make_om({YES: book(0.45, 100), NO: book(0.50, 100)})
    result = BundleExecutor(om).execute_bundle(opp())
    assert result["status"] == "bundle_complete"
    assert result["leg1"]["filled_size"] == result["leg2"]["filled_size"] == 50
    assert result["hedge"]["is_hedged"]


def test_one_leg_missing_liquidity_is_partial_fill():
    om = make_om({YES: book(0.45, 100), NO: book(0.50, 10)})
    result = BundleExecutor(om).execute_bundle(opp())
    assert result["status"] == "partial_fill"
    assert result["hedge"]["unhedged_yes"] == 50
    assert result["hedge"]["action"] == "alert_manual"


def test_price_moved_on_both_legs_is_no_fill():
    om = make_om({YES: book(0.47, 100), NO: book(0.52, 100)})
    result = BundleExecutor(om).execute_bundle(opp())
    assert result["status"] == "no_fill"
