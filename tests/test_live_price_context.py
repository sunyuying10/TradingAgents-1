"""The manual real-time price override must reach the analysis engine, not just
the plan layer — it is threaded into the shared instrument context so every
agent anchors to the current price (bug: filling the UI price field only changed
P/L display, while the multi-agent debate still used the delayed daily close)."""

import pytest

from web.backend.analyze import _with_live_price


@pytest.mark.unit
class TestLivePriceContext:
    BASE = "NVDA is NVIDIA Corporation, a US-listed semiconductor company."

    def test_no_override_leaves_context_unchanged(self):
        assert _with_live_price(self.BASE, "NVDA", None) == self.BASE

    def test_override_is_injected_with_price_and_ticker(self):
        out = _with_live_price(self.BASE, "NVDA", 211.0)
        assert out.startswith(self.BASE)          # original identity preserved
        assert "$211.0" in out                    # the live price is present
        assert "NVDA" in out
        assert "LATEST" in out                    # framed as the current price
        # honest about the limitation: indicators still use the close series
        assert "indicators" in out.lower()

    def test_override_survives_a_share_style_price(self):
        out = _with_live_price("601231.SS identity", "601231.SS", 28.87)
        assert "$28.87" in out and "601231.SS" in out

    def test_user_source_says_user_provided(self):
        out = _with_live_price(self.BASE, "NVDA", 211.0, source="user")
        assert "user provided" in out.lower()

    def test_fetched_source_is_labelled_auto_fetched_not_user(self):
        out = _with_live_price(self.BASE, "NVDA", 211.59, source="fetched")
        assert "$211.59" in out
        assert "auto-fetched" in out.lower() or "yahoo" in out.lower()
        assert "user provided" not in out.lower()   # must not misattribute to the user
