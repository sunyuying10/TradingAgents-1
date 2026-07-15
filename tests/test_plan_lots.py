"""Market-aware sizing in the web action plan: A-shares trade in 100-share lots,
US stocks in single shares."""

import pytest

from web.backend.plan import _lot_size, _orders


@pytest.mark.unit
class TestLotSize:
    def test_a_share_suffixes(self):
        assert _lot_size("601231.SS") == 100
        assert _lot_size("000001.SZ") == 100

    def test_us_and_others(self):
        assert _lot_size("NVDA") == 1
        assert _lot_size("0700.HK") == 1


def _qty(orders, otype):
    return [o["shares"] for o in orders if o["type"] == otype]


@pytest.mark.unit
class TestAShareLots:
    def test_single_lot_underweight_is_binary(self):
        orders, notes = _orders("bearish", 30.76, 28.87, 100, None, 27.0, 0.55, 100)
        # A single lot can't be partially trimmed — it's a binary hold-or-clear.
        # Still emit ONE concrete clear price: sell the whole lot into strength.
        assert _qty(orders, "sell_all") == [100]
        assert all(o["type"] == "sell_all" for o in orders)
        assert orders[0]["price"] == 31.07  # 30.76 * 1.01, sell into strength
        types = {n["type"] for n in notes}
        assert "sell_all_binary" in types and "a_lot" in types

    def test_multi_lot_sell_rounds_to_lots(self):
        orders, _ = _orders("bearish", 30.76, 28.87, 300, None, 27.0, 0.55, 100)
        # 0.55*300 = 165 → nearest lot = 200 sold now, 100 kept.
        assert _qty(orders, "sell_now") == [200]
        assert _qty(orders, "sell_break") == [100]

    def test_buy_rounds_to_whole_lots(self):
        orders, _ = _orders("bullish", 30.76, 28.87, 100, 35.0, 27.0, 0.55, 100)
        for o in orders:
            assert o["shares"] % 100 == 0 and o["shares"] > 0


@pytest.mark.unit
class TestUsSingleShares:
    def test_us_buy_keeps_single_share_tranches(self):
        orders, _ = _orders("bullish", 204.12, 196.6, 1, 235.0, 189.0, 0.55, 1)
        assert _qty(orders, "buy_limit") == [1, 1]
        assert _qty(orders, "buy_breakout") == [1]

    def test_us_sell_is_per_share(self):
        orders, _ = _orders("bearish", 47.27, 67.09, 100, 43.0, 43.0, 0.55, 1)
        assert _qty(orders, "sell_now") == [55]
        assert _qty(orders, "sell_break") == [45]
