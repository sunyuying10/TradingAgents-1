"""Tests for the shared rating heuristic and the SignalProcessor adapter.

The Portfolio Manager produces a typed PortfolioDecision via structured
output and renders it to markdown that always contains a ``**Rating**: X``
header.  The deterministic heuristic in ``tradingagents.agents.utils.rating``
is therefore sufficient to extract the rating downstream — no second LLM
call is needed — and SignalProcessor is now a thin adapter that delegates
to it.
"""

import pytest

from tradingagents.agents.utils.rating import RATINGS_5_TIER, parse_rating
from tradingagents.graph.signal_processing import SignalProcessor

# ---------------------------------------------------------------------------
# Heuristic parser
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestParseRating:
    def test_explicit_label_buy(self):
        assert parse_rating("Rating: Buy\nReasoning here.") == "Buy"

    def test_explicit_label_overweight(self):
        assert parse_rating("Rating: Overweight\nDetails.") == "Overweight"

    def test_explicit_label_with_markdown_bold_value(self):
        # Regression: Rating: **Sell** — markdown around the value.
        assert parse_rating("Rating: **Sell**\nExit immediately.") == "Sell"

    def test_explicit_label_with_markdown_bold_label(self):
        assert parse_rating("**Rating**: Underweight\nTrim exposure.") == "Underweight"

    def test_rendered_pm_markdown_shape(self):
        # The exact shape produced by render_pm_decision must always parse.
        text = (
            "**Rating**: Buy\n\n"
            "**Executive Summary**: Enter at $189-192, 6% portfolio cap.\n\n"
            "**Investment Thesis**: AI capex cycle intact; institutional flows constructive."
        )
        assert parse_rating(text) == "Buy"

    def test_explicit_label_wins_over_prose_with_markdown(self):
        text = (
            "The buy thesis is weakened by guidance.\n"
            "Rating: **Sell**\n"
            "Exit before earnings."
        )
        assert parse_rating(text) == "Sell"

    def test_no_rating_returns_default(self):
        assert parse_rating("No clear directional signal at this time.") == "Hold"

    def test_no_rating_custom_default(self):
        assert parse_rating("Plain prose.", default="Underweight") == "Underweight"

    def test_all_five_tiers_recognised(self):
        for r in RATINGS_5_TIER:
            assert parse_rating(f"Rating: {r}") == r

    # --- Chinese free-text fallback (output_language=简体中文) ----------------
    # When structured output falls back to free text, the PM writes a Chinese
    # label "评级：**X**" (keyword 评级, fullwidth colon, no space) and the prose
    # says things like "不是Hold" — which used to make the parser return Hold.

    def test_chinese_label_fullwidth_colon(self):
        # Regression for the 601231.SS bug: was parsed as Hold, should be Underweight.
        text = (
            "# 最终交易决定：环旭电子\n"
            "## 评级：**Underweight**\n"
            "## 交易动作：**分批减持25-35%**\n"
            "## 二、为什么不是Hold，也不是原方案的Sell\n"
        )
        assert parse_rating(text) == "Underweight"

    def test_chinese_label_halfwidth_colon(self):
        assert parse_rating("评级: Sell\n清仓离场。") == "Sell"

    def test_chinese_label_wins_over_negated_prose(self):
        text = "## 评级：**Sell**\n我们不选Hold，也不是Buy。"
        assert parse_rating(text) == "Sell"

    def test_negated_rating_words_skipped_in_fallback(self):
        # No explicit label; must skip negated words and pick the real call.
        assert parse_rating("本案不是Hold，我们选择 Overweight 建仓。") == "Overweight"

    def test_only_negated_ratings_returns_default(self):
        assert parse_rating("我们不选Sell，也不是Buy。") == "Hold"

    def test_rating_not_matched_as_substring(self):
        # "Buyback" / "oversell" must not be read as Buy / Sell.
        assert parse_rating("Heavy buyback and oversell risk, no call.") == "Hold"


# ---------------------------------------------------------------------------
# SignalProcessor: thin adapter over the heuristic
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestSignalProcessor:
    def test_returns_rating_from_pm_markdown(self):
        sp = SignalProcessor()
        md = "**Rating**: Overweight\n\n**Executive Summary**: Build gradually."
        assert sp.process_signal(md) == "Overweight"

    def test_makes_no_llm_calls(self):
        """SignalProcessor must not invoke the LLM it was constructed with —
        the rating is parseable from the rendered PM markdown directly."""
        from unittest.mock import MagicMock

        llm = MagicMock()
        sp = SignalProcessor(llm)
        sp.process_signal("Rating: Buy\nDetails.")
        llm.invoke.assert_not_called()
        llm.with_structured_output.assert_not_called()

    def test_default_when_no_rating_present(self):
        sp = SignalProcessor()
        assert sp.process_signal("Plain prose without a recommendation.") == "Hold"
