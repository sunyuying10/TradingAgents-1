"""Consensus aggregation: fold N stochastic analysis draws into a vote split and
median/lo/hi target/stop bands, so a decision rests on the distribution rather
than one lucky draw (the run-to-run flip-flop the single-run signal exhibits)."""

import pytest

from web.backend.analyze import _aggregate_consensus


@pytest.mark.unit
class TestConsensusAggregation:
    def test_vote_split_and_modal_signal(self):
        draws = [
            {"signal": "Hold", "target": 225, "stop": 199},
            {"signal": "Hold", "target": 230, "stop": 200},
            {"signal": "Overweight", "target": 245, "stop": 195},
            {"signal": "Hold", "target": 228, "stop": 198},
            {"signal": "Overweight", "target": 240, "stop": 196},
        ]
        c = _aggregate_consensus("NVDA", draws, price=210.0)
        assert c["n"] == 5
        assert c["votes"] == {"Hold": 3, "Overweight": 2}
        assert c["modal_signal"] == "Hold"
        assert c["agreement"] == 0.6                     # 3/5
        assert c["target"]["median"] == 230              # sorted 225,228,230,240,245 → mid 230
        assert c["target"]["lo"] == 225 and c["target"]["hi"] == 245
        assert c["stop"]["median"] == 198                # sorted 195,196,198,199,200 → mid 198

    def test_failed_draws_are_excluded_not_fatal(self):
        draws = [
            {"signal": "Underweight", "target": 155, "stop": 145},
            {"signal": None, "error": "boom"},           # a crashed draw
            {"signal": "Underweight", "target": 160, "stop": 150},
        ]
        c = _aggregate_consensus("SKHY", draws, price=175.0)
        assert c["n"] == 2                               # only the two real draws count
        assert c["votes"] == {"Underweight": 2}
        assert c["modal_signal"] == "Underweight"

    def test_all_draws_failed_is_graceful(self):
        c = _aggregate_consensus("X", [{"signal": None}], price=None)
        assert c["n"] == 0
        assert c["modal_signal"] == "N/A"
        assert c["target"] is None and c["stop"] is None

    def test_missing_targets_still_report_signal(self):
        draws = [{"signal": "Hold", "target": None, "stop": None},
                 {"signal": "Hold", "target": 100, "stop": 90}]
        c = _aggregate_consensus("Y", draws, price=95.0)
        assert c["votes"] == {"Hold": 2}
        assert c["target"] == {"median": 100, "lo": 100, "hi": 100, "n": 1}
