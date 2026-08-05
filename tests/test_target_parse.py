"""Target/stop extraction from the analysis text (``_num_after``) plus the
build_plan plausibility backstop.

Regression: on newer models' Chinese markdown output, a bare "first number after
the label" regex mistook a list marker ("2.") or a horizon ("12 个月") for the
price target — a $328 stock got a $2 target and a -99% "upside". The parser now
prefers a currency-tagged number ($/¥), and a level wildly off the price is
dropped rather than turned into a nonsense order ladder."""

import pytest

from web.backend.plan import _num_after, build_plan

TARGET_KWS = ["Price Target", "目标价格", "目标价"]
STOP_KWS = ["Stop Loss", "止损"]


@pytest.mark.unit
class TestNumAfterPrefersCurrency:
    def test_currency_tagged_wins_over_list_marker(self):
        # The bug: "目标价" followed by a numbered list; $350 is the real target.
        text = "目标价\n\n2. 未来 12 个月内,我们看到 $350 的上行空间。"
        assert _num_after(text, TARGET_KWS) == 350.0

    def test_horizon_number_not_taken_as_price(self):
        text = "目标价格区间(12 个月):$402.50"
        assert _num_after(text, TARGET_KWS) == 402.5

    def test_plain_dollar_target(self):
        text = "综合来看,目标价 $328.05,较现价有上行。"
        assert _num_after(text, TARGET_KWS) == 328.05

    def test_comma_grouped_price(self):
        text = "Price Target: $1,234.50 over the next year."
        assert _num_after(text, TARGET_KWS) == 1234.5

    def test_stop_loss_extracted(self):
        text = "止损设在 $285 附近,跌破则离场。"
        assert _num_after(text, STOP_KWS) == 285.0

    def test_bare_number_fallback_when_no_currency(self):
        # No $ anywhere near the label → fall back to the bare number.
        text = "目标价 350 元(未标货币符号)。"
        assert _num_after(text, TARGET_KWS) == 350.0

    def test_missing_label_returns_none(self):
        assert _num_after("没有给出任何价格。", TARGET_KWS) is None


@pytest.mark.unit
class TestBuildPlanPlausibilityGuard:
    def test_absurd_parsed_target_is_dropped(self):
        # Simulate the misparse leaking through: a $2 target for a $328 stock.
        state = {"final_trade_decision": "目标价\n2. GOOG 看多,$2 不是价格"}
        plan = build_plan("Overweight", "GOOG", None, None, state, price=328.05)
        # $2 is 0.006× the price → dropped, no bogus target/ladder from it.
        assert plan["target"] is None

    def test_real_target_survives_guard(self):
        state = {"final_trade_decision": "目标价 $360,止损 $285。"}
        plan = build_plan("Overweight", "GOOG", None, None, state, price=328.05)
        assert plan["target"] == 360.0
        assert plan["stop"] == 285.0

    def test_explicit_override_still_guarded(self):
        # Consensus feeds a median target; a garbage median is still dropped.
        plan = build_plan("Overweight", "GOOG", None, None, {}, price=328.05, target=2.0)
        assert plan["target"] is None
