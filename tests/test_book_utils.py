from bot.scanner.book_utils import best_price, depth_at_price, normalize_book

# Shape returned by GET https://clob.polymarket.com/book: asks high->low, bids low->high.
RAW_BOOK = {
    "asks": [{"price": "0.999", "size": "1000"}, {"price": "0.50", "size": "30"}, {"price": "0.48", "size": "20"}],
    "bids": [{"price": "0.001", "size": "1000"}, {"price": "0.44", "size": "15"}, {"price": "0.46", "size": "10"}],
}


def test_best_levels_are_not_the_first_raw_element():
    book = normalize_book(RAW_BOOK)
    assert best_price(book["asks"]) == 0.48
    assert best_price(book["bids"]) == 0.46


def test_depth_at_price():
    book = normalize_book(RAW_BOOK)
    assert depth_at_price(book["asks"], 0.48) == 20
    assert depth_at_price(book["asks"], 0.50) == 50
    assert depth_at_price(book["bids"], 0.44, side="SELL") == 25


def test_empty_book():
    book = normalize_book(None)
    assert best_price(book["asks"]) is None
    assert depth_at_price(book["asks"], 1.0) == 0
