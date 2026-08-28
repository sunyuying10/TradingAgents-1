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
        # Modal is Hold, so the band only pools the 3 Hold draws — the 2
        # Overweight draws' (bullish-camp) target/stop don't belong in a band
        # meant to represent "the levels for acting on the modal signal".
        assert c["target"]["median"] == 228              # sorted 225,228,230 → mid 228
        assert c["target"]["lo"] == 225 and c["target"]["hi"] == 230 and c["target"]["n"] == 3
        assert c["stop"]["median"] == 199                # sorted 198,199,200 → mid 199
        assert c["stop"]["n"] == 3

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

    def test_misparsed_target_excluded_from_band(self):
        # A single draw misparsed a $2 target for a $328 stock — it must not drag
        # the median band. Only the plausible targets shape the band.
        draws = [
            {"signal": "Overweight", "target": 2.0, "stop": 285},    # garbage
            {"signal": "Overweight", "target": 350, "stop": 285},
            {"signal": "Overweight", "target": 360, "stop": 288},
        ]
        c = _aggregate_consensus("GOOG", draws, price=328.05)
        assert c["target"]["n"] == 2                    # the $2 draw dropped
        assert c["target"]["median"] == 355             # median of 350, 360
        assert c["target"]["lo"] == 350                 # not 2

    def test_bearish_stop_above_price_is_dropped(self):
        # Regression: a Sell/Underweight draw's "Stop Loss" sometimes reads as
        # short-thesis-invalidation (above price) — a valid concept, but not
        # what plan.py's order ladder uses "stop" for (a downside breakdown
        # level, below price). Showing it as "止损" next to a below-price
        # target is backwards-looking and confusing, so it must not enter the
        # band; every draw here has stop > price, so the band should be empty
        # rather than a misleading median.
        draws = [
            {"signal": "Underweight", "target": 32.45, "stop": 40.7},
            {"signal": "Underweight", "target": 32.45, "stop": 40.5},
            {"signal": "Underweight", "target": 32.45, "stop": 37.0},
        ]
        c = _aggregate_consensus("600522.SS", draws, price=35.41)
        assert c["target"]["median"] == 32.45            # target correctly below price
        assert c["stop"] is None                          # no plausible (below-price) stop

    def test_bearish_stop_below_price_is_kept(self):
        draws = [
            {"signal": "Underweight", "target": 32.45, "stop": 33.0},
            {"signal": "Underweight", "target": 32.45, "stop": 34.0},
        ]
        c = _aggregate_consensus("600522.SS", draws, price=35.41)
        assert c["stop"] == {"median": 33.5, "lo": 33.0, "hi": 34.0, "n": 2}

    def test_bearish_target_above_price_is_dropped(self):
        draws = [{"signal": "Underweight", "target": 40.0, "stop": 33.0}]
        c = _aggregate_consensus("600522.SS", draws, price=35.41)
        assert c["target"] is None                        # an "upside target" on a Sell call is nonsense
        assert c["stop"]["median"] == 33.0

    def test_bullish_target_below_price_is_dropped(self):
        draws = [{"signal": "Overweight", "target": 30.0, "stop": 33.0}]
        c = _aggregate_consensus("600522.SS", draws, price=35.41)
        assert c["target"] is None                        # a "downside target" on a Buy call is nonsense
        assert c["stop"]["median"] == 33.0                # stop correctly sits below price — kept

    def test_bullish_stop_above_price_is_dropped(self):
        draws = [{"signal": "Overweight", "target": 40.0, "stop": 36.0}]
        c = _aggregate_consensus("600522.SS", draws, price=35.41)
        assert c["target"]["median"] == 40.0               # target correctly above price — kept
        assert c["stop"] is None                            # protective stop above entry is nonsense

    def test_hold_signal_target_stop_not_direction_filtered(self):
        # A Hold call has no direction, so only the magnitude sanity check
        # (0.1x-10x price) applies — matches the pre-existing behavior.
        draws = [{"signal": "Hold", "target": 40.0, "stop": 40.0}]
        c = _aggregate_consensus("600522.SS", draws, price=35.41)
        assert c["target"]["median"] == 40.0
        assert c["stop"]["median"] == 40.0

    def test_off_camp_draw_does_not_leak_into_modal_band(self):
        # Regression (real NVDA run): 3 Overweight + 1 Hold + 1 Underweight.
        # The lone Hold draw's stop (279, above price) is direction-unfiltered
        # on its own, but it must not leak into the Overweight-modal band —
        # otherwise the displayed range spans across the current price
        # ($208.16-$279 straddling $227.98), which looks like "the stop is
        # above the target" even though the two numbers are from unrelated,
        # non-comparable calls.
        draws = [
            {"signal": "Overweight", "target": None, "stop": 208.16},
            {"signal": "Hold", "target": None, "stop": 279.0},
            {"signal": "Underweight", "target": None, "stop": 220.0},
            {"signal": "Overweight", "target": None, "stop": 212.0},
            {"signal": "Overweight", "target": None, "stop": 215.0},
        ]
        c = _aggregate_consensus("NVDA", draws, price=227.98)
        assert c["modal_signal"] == "Overweight"
        # Only the 3 Overweight (bull-camp) draws' stops count — Hold's 279
        # and Underweight's 220 (bear camp, different direction) are excluded.
        assert c["stop"] == {"median": 212.0, "lo": 208.16, "hi": 215.0, "n": 3}


@pytest.mark.unit
class TestConsensusFanOut:
    """start_consensus runs every ticker in the request (not just the first row)
    and publishes one aggregated consensus per ticker."""

    def _wait(self, rid, timeout=5.0):
        import time

        from web.backend.analyze import get_run
        deadline = time.time() + timeout
        while time.time() < deadline:
            st = get_run(rid)
            if st and st.get("done"):
                return st
            time.sleep(0.02)
        raise AssertionError("consensus run did not finish in time")

    def test_all_rows_get_a_consensus(self, monkeypatch):
        import web.backend.analyze as az
        from web.backend.schemas import AnalyzeRequest, Position

        # Deterministic per-ticker draw, no LLM / network.
        by_ticker = {"AAA": "Overweight", "BBB": "Underweight", "CCC": "Hold"}

        def fake_draw(ticker, date, config, cancel, price):
            return {"signal": by_ticker[ticker], "target": 100.0, "stop": 90.0}

        monkeypatch.setattr(az, "_analyze_draw", fake_draw)
        monkeypatch.setattr(az.plan_mod, "live_price", lambda tk: 95.0)
        # start_consensus resolves tickers (auto-suffixing bare A-share codes) the
        # same way a normal run does — stub it out so the test stays offline/fast.
        monkeypatch.setattr(
            az, "resolve_all",
            lambda tickers: [{"input": t, "ok": True, "resolved": t, "name": "", "note": ""} for t in tickers])

        req = AnalyzeRequest(
            positions=[Position(ticker=t) for t in ("AAA", "BBB", "CCC")],
            date="2026-07-23")
        rid = az.start_consensus(req, n=3)
        st = self._wait(rid)

        cons = {c["ticker"]: c for c in st["consensus"]}
        assert set(cons) == {"AAA", "BBB", "CCC"}                 # every row, not just AAA
        assert all(c["n"] == 3 for c in cons.values())           # N draws each
        assert cons["AAA"]["modal_signal"] == "Overweight"
        assert cons["BBB"]["modal_signal"] == "Underweight"
        assert cons["CCC"]["modal_signal"] == "Hold"
        # Progress is tracked per ticker.
        assert set(st["progress"]["tickers"]) == {"AAA", "BBB", "CCC"}
        assert st["progress"]["tickers"]["AAA"]["done"] == 3

    def test_empty_request_finishes_clean(self, monkeypatch):
        import web.backend.analyze as az
        from web.backend.schemas import AnalyzeRequest

        rid = az.start_consensus(AnalyzeRequest(positions=[], date="2026-07-23"), n=3)
        st = self._wait(rid)
        assert st["consensus"] == []
        assert st["error"] is None

    def test_bare_a_share_code_is_auto_suffixed(self, monkeypatch):
        """Regression: a bare 6-digit A-share code (e.g. "688825", no .SS/.SZ)
        must be resolved to its Yahoo symbol before draws run — otherwise yfinance
        can't find it and every draw fails ("possibly delisted; no timezone
        found"), surfacing as "no valid samples (all failed)" in the UI."""
        import web.backend.analyze as az
        from web.backend.schemas import AnalyzeRequest, Position

        def fake_draw(ticker, date, config, cancel, price):
            assert ticker == "688825.SS", f"draw ran against unresolved ticker {ticker!r}"
            return {"signal": "Hold", "target": 100.0, "stop": 90.0}

        def fake_resolve_all(tickers):
            assert tickers == ["688825"]
            return [{"input": "688825", "ok": True, "resolved": "688825.SS", "name": "", "note": "fixed"}]

        monkeypatch.setattr(az, "_analyze_draw", fake_draw)
        monkeypatch.setattr(az, "resolve_all", fake_resolve_all)
        monkeypatch.setattr(az.plan_mod, "live_price", lambda tk: 95.0)

        req = AnalyzeRequest(positions=[Position(ticker="688825")], date="2026-07-23")
        rid = az.start_consensus(req, n=2)
        st = self._wait(rid)

        assert st["error"] is None
        assert st["autofix"] == [{"from": "688825", "to": "688825.SS"}]
        cons = {c["ticker"]: c for c in st["consensus"]}
        assert set(cons) == {"688825.SS"}
        assert cons["688825.SS"]["n"] == 2
        assert set(st["progress"]["tickers"]) == {"688825.SS"}

    def test_unresolvable_ticker_reports_invalid_and_stops(self, monkeypatch):
        import web.backend.analyze as az
        from web.backend.schemas import AnalyzeRequest, Position

        def fake_resolve_all(tickers):
            return [{"input": "BOGUS", "ok": False, "resolved": None, "name": "", "note": "missing"}]

        def fail_draw(*a, **kw):
            raise AssertionError("should not run any draws for an unresolvable ticker")

        monkeypatch.setattr(az, "resolve_all", fake_resolve_all)
        monkeypatch.setattr(az, "_analyze_draw", fail_draw)

        req = AnalyzeRequest(positions=[Position(ticker="BOGUS")], date="2026-07-23")
        rid = az.start_consensus(req, n=2)
        st = self._wait(rid)

        assert st["consensus"] == []
        assert st["invalid"] == [{"input": "BOGUS", "ok": False, "resolved": None, "name": "", "note": "missing"}]


@pytest.mark.unit
class TestFinishTickerReports:
    """The consensus attaches ONE representative draw's report chain — the draw
    whose signal matches the modal — so the card can show the reasoning."""

    def test_reports_from_modal_matching_draw(self):
        from web.backend.analyze import _finish_ticker

        draws = [
            {"signal": "Hold", "target": 100, "stop": 90, "reports": {"final_trade_decision": "HOLD-A"}},
            {"signal": "Overweight", "target": 120, "stop": 95, "reports": {"final_trade_decision": "OW"}},
            {"signal": "Hold", "target": 110, "stop": 92, "reports": {"final_trade_decision": "HOLD-B"}},
        ]
        c = _finish_ticker("NVDA", draws, 100.0, None)
        assert c["modal_signal"] == "Hold"
        # Reports come from a Hold draw (the modal), not the Overweight one.
        assert c["reports"]["final_trade_decision"] in ("HOLD-A", "HOLD-B")

    def test_reports_fallback_when_modal_draw_lacks_them(self):
        from web.backend.analyze import _finish_ticker

        draws = [
            {"signal": "Hold", "target": 100, "stop": 90},                       # modal, no reports
            {"signal": "Overweight", "target": 120, "stop": 95, "reports": {"final_trade_decision": "OW"}},
        ]
        c = _finish_ticker("NVDA", draws, 100.0, None)
        # Falls back to the first draw that actually has reports.
        assert c["reports"]["final_trade_decision"] == "OW"

    def test_reports_none_when_no_draw_has_them(self):
        from web.backend.analyze import _finish_ticker

        draws = [{"signal": "Hold", "target": 100, "stop": 90}]
        c = _finish_ticker("NVDA", draws, 100.0, None)
        assert c["reports"] is None
