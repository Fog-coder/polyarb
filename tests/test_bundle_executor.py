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


class FlakyOM:
    """Order manager whose YES leg crashes after the NO leg has filled."""

    def place_order(self, token_id, side, price, size, **kwargs):
        if token_id == YES:
            raise TimeoutError("read timed out")
        return {"orderID": "1", "tokenID": token_id, "side": side, "price": price, "size": size,
                "status": "FILLED", "filled_size": size, "error": None}


def test_crash_on_one_leg_keeps_the_other_leg_and_is_not_no_fill():
    result = BundleExecutor(FlakyOM()).execute_bundle(opp())
    assert result["status"] == "partial_fill"
    assert result["uncertain"] is True
    assert result["leg1"]["status"] == "UNKNOWN"
    assert result["leg2"]["status"] == "FILLED"
    assert result["hedge"]["unhedged_no"] == 50


def test_unknown_on_both_legs_is_never_reported_as_no_fill():
    class DownOM:
        def place_order(self, token_id, side, price, size, **kwargs):
            raise ConnectionError("network down")

    result = BundleExecutor(DownOM()).execute_bundle(opp())
    assert result["status"] == "partial_fill"
    assert result["uncertain"] is True


class FakeClient:
    def __init__(self, exc):
        self.exc = exc

    def create_and_post_order(self, *args, **kwargs):
        raise self.exc


class ApiError(Exception):
    def __init__(self, status_code):
        super().__init__(f"status {status_code}")
        self.status_code = status_code


def test_order_refused_by_exchange_is_rejected():
    om = OrderManager(client=FakeClient(ApiError(400)))
    assert om.place_order(YES, "BUY", 0.45, 50)["status"] == "REJECTED"


def test_timeout_or_server_error_is_unknown_not_rejected():
    for exc in (ApiError(None), ApiError(503), TimeoutError("read timed out")):
        om = OrderManager(client=FakeClient(exc))
        assert om.place_order(YES, "BUY", 0.45, 50)["status"] == "UNKNOWN"
