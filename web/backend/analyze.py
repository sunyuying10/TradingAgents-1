"""Run the TradingAgents graph and stream progress as SSE events.

The graph is synchronous and long-running, so the actual work happens in a
worker thread that pushes events onto an asyncio queue; the async generator
drains that queue into Server-Sent Events without blocking the event loop.
"""

from __future__ import annotations

import json
import re
import statistics
import threading
import uuid
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from tradingagents.default_config import DEFAULT_CONFIG
from tradingagents.graph.trading_graph import TradingAgentsGraph

from . import plan as plan_mod
from .resolve import resolve_all
from .schemas import AnalyzeRequest

# Report keys in pipeline order (mirrors the CLI/Streamlit STAGE_ORDER).
STAGE_KEYS = [
    "market_report", "sentiment_report", "news_report", "fundamentals_report",
    "investment_plan", "trader_investment_plan", "final_trade_decision",
]


class _Cancelled(Exception):
    """Raised inside the worker when the client disconnects / hits Stop."""


# Tickers run concurrently, each in its own graph instance. The LLM stages (the
# slow part) overlap; only the shared memory-file bookkeeping is serialized.
_MAX_PARALLEL = 6
_MEM_LOCK = threading.Lock()


def _asset_type(ticker: str) -> str:
    return "crypto" if ticker.strip().upper().endswith("-USD") else "stock"


def _has(state: dict, key: str) -> bool:
    val = state.get(key)
    return bool(val) and str(val).strip() != ""


def _build_config(req: AnalyzeRequest) -> dict:
    config = DEFAULT_CONFIG.copy()
    if req.provider:
        config["llm_provider"] = req.provider
    if req.deep_model:
        config["deep_think_llm"] = req.deep_model
    if req.quick_model:
        config["quick_think_llm"] = req.quick_model
    if req.backend_url:
        config["backend_url"] = req.backend_url
    config["max_debate_rounds"] = 1 if req.fast else req.debate_rounds
    config["max_risk_discuss_rounds"] = 1 if req.fast else req.risk_rounds
    config["output_language"] = req.language
    return config


def _reports_payload(final_state: dict) -> dict:
    """Serializable slice of the final state for the frontend."""
    out = {k: str(final_state.get(k, "") or "") for k in STAGE_KEYS}
    out["company_of_interest"] = final_state.get("company_of_interest", "")
    inv = final_state.get("investment_debate_state") or {}
    risk = final_state.get("risk_debate_state") or {}
    out["bull_history"] = str(inv.get("bull_history", "") or "")
    out["bear_history"] = str(inv.get("bear_history", "") or "")
    out["risk_risky"] = str(risk.get("risky_history", "") or "")
    out["risk_safe"] = str(risk.get("safe_history", "") or "")
    out["risk_neutral"] = str(risk.get("neutral_history", "") or "")
    return out


def _with_live_price(instrument_context: str, ticker: str, price, source: str = "user") -> str:
    """Thread the current price into the shared instrument context.

    Every agent reads ``instrument_context``, so appending a live-price note here
    anchors the whole graph's entry/exit-timing, target, and above/below-level
    reasoning to the current price instead of the delayed daily close that ends
    the OHLCV history. The historical indicators (RSI/MACD/MAs) still come from
    the close series — the note says so and asks the agents to reconcile the gap.

    ``source`` picks the honest provenance wording: ``"user"`` for a price the
    user typed (e.g. a broker's real-time quote), ``"fetched"`` for the latest
    price auto-pulled from Yahoo (intraday during market hours, otherwise the last
    regular close; possibly delayed up to ~15 min). Returns the context unchanged
    when no price is available.
    """
    if price is None:
        return instrument_context
    if source == "fetched":
        origin = (
            f"The latest market price for {ticker} auto-fetched from Yahoo is ${price} "
            f"(intraday during market hours, otherwise the last regular-session close; "
            f"it can be delayed up to ~15 min and excludes pre/post-market)"
        )
    else:
        origin = (
            f"The user provided a current real-time price of ${price} for {ticker} "
            f"(e.g. from their broker)"
        )
    return (
        f"{instrument_context}\n\n[Current price] {origin}, which is more recent than "
        f"the delayed daily close that ends the OHLCV history. Treat ${price} as the "
        f"LATEST/current price when judging entry/exit timing, price targets, and "
        f"whether price sits above or below key technical levels. The historical "
        f"technical indicators (RSI/MACD/moving averages) remain computed from the "
        f"daily close series and are unchanged; reconcile any gap explicitly."
    )


def _run_ticker(ticker: str, date: str, pos, config: dict, emit, cancel) -> None:
    """Analyze one ticker end-to-end in its own graph instance, emitting events.

    Each ticker gets a fresh TradingAgentsGraph so concurrent runs don't share
    mutable state; only the memory-file read/write is serialized via _MEM_LOCK.
    """
    if cancel.is_set():
        return
    cost = pos.cost if pos else None
    shares = pos.shares if pos else None
    budget = pos.budget if pos else None
    emit({"event": "ticker_start", "ticker": ticker})
    try:
        asset_type = _asset_type(ticker)
        ta = TradingAgentsGraph(debug=False, config=config)
        with _MEM_LOCK:
            try:
                ta._resolve_pending_entries(ticker)
            except Exception:  # noqa: BLE001
                pass
            past_context = ta.memory_log.get_past_context(ticker)
        instrument_context = ta.resolve_instrument_context(ticker, asset_type)
        # Anchor the analysis to the current price: the user's override if given,
        # else the latest price Yahoo has right now (near-real-time intraday during
        # market hours) so a session's move away from yesterday's close is reflected
        # in the decision — the plan layer still fetches its own fresh price at the end.
        override = pos.price if pos else None
        eff_price = override if override is not None else plan_mod.live_price(ticker)
        instrument_context = _with_live_price(
            instrument_context, ticker, eff_price,
            source="user" if override is not None else "fetched")
        init_state = ta.propagator.create_initial_state(
            ticker, date, asset_type=asset_type,
            past_context=past_context, instrument_context=instrument_context,
        )
        args = ta.propagator.get_graph_args()

        done: set[str] = set()
        final_state: dict = {}
        for chunk in ta.graph.stream(init_state, **args):
            if cancel.is_set():
                raise _Cancelled()
            final_state.update(chunk)
            for key in STAGE_KEYS:
                if key not in done and _has(final_state, key):
                    done.add(key)
                    emit({"event": "stage", "ticker": ticker, "stage": key})

        signal = ta.process_signal(final_state.get("final_trade_decision", ""))
        saved = None
        with _MEM_LOCK:
            try:
                ta.memory_log.store_decision(
                    ticker=ticker, trade_date=date,
                    final_trade_decision=final_state.get("final_trade_decision", ""))
                saved = ta.save_reports(final_state, ticker)
            except Exception:  # noqa: BLE001 — persistence is best-effort
                pass
        plan = plan_mod.build_plan(signal, ticker, cost, shares, final_state, budget=budget,
                                   price=(pos.price if pos else None))
        # Snapshot holdings + the price the plan actually used, so loading this run
        # from history reproduces these exact numbers instead of re-fetching a live
        # price that drifts intraday (build_plan is done, so plan["price"] is final).
        _write_position(saved, cost, shares, budget, price=plan.get("price"))
        emit({
            "event": "ticker_done", "ticker": ticker, "signal": signal,
            "reports": _reports_payload(final_state), "plan": plan,
            "cost": cost, "shares": shares,
        })
    except _Cancelled:
        pass  # Stop pressed — leave this ticker unfinished
    except Exception as exc:  # noqa: BLE001 — one failure shouldn't sink the batch
        emit({"event": "ticker_error", "ticker": ticker, "error": str(exc)})


def _worker(req: AnalyzeRequest, emit, cancel) -> None:
    """Validate, then run all tickers concurrently, emitting events."""
    positions = {(p.ticker or "").strip().upper(): p for p in req.positions if (p.ticker or "").strip()}
    tickers = list(positions.keys())

    if req.validate_tickers and tickers:
        resolutions = resolve_all(tickers)
        bad = [r for r in resolutions if not r["ok"]]
        if bad:
            emit({"event": "invalid", "resolutions": resolutions})
            return
        # Carry positions over to resolved (possibly suffixed) symbols.
        new_positions = {}
        new_tickers = []
        for r in resolutions:
            sym = r["resolved"]
            new_positions[sym] = positions.get(r["input"], None)
            new_tickers.append(sym)
        positions, tickers = new_positions, new_tickers
        fixes = [{"from": r["input"], "to": r["resolved"]} for r in resolutions if r["note"] == "fixed"]
        if fixes:
            emit({"event": "autofix", "fixes": fixes})

    if not tickers:
        return
    config = _build_config(req)
    workers = min(len(tickers), _MAX_PARALLEL)
    with ThreadPoolExecutor(max_workers=workers) as ex:
        futures = [ex.submit(_run_ticker, tk, req.date, positions.get(tk), config, emit, cancel) for tk in tickers]
        for f in futures:
            f.result()  # per-ticker errors already handled inside _run_ticker


# --- Run registry: analysis runs as a background job; the frontend polls -----
# This replaces SSE streaming, which buffering proxies (e.g. Privoxy) break over
# a long-lived connection. Short poll requests are immune to that.
_RUNS: dict[str, dict] = {}


def start_run(req: AnalyzeRequest) -> str:
    """Kick off an analysis in a background thread; return its run id."""
    rid = uuid.uuid4().hex[:12]
    n = len([p for p in req.positions if (p.ticker or "").strip()])
    lock = threading.Lock()
    state: dict = {
        "status": "running",
        # tickers: { TICKER: {stages: [...], status: running|done|error} } — per
        # ticker because they run concurrently now.
        "progress": {"n": n, "tickers": {}},
        "results": [], "autofix": None, "invalid": None, "error": None, "done": False,
        "_cancel": threading.Event(),
    }
    _RUNS[rid] = state

    def _tp(ticker: str) -> dict:
        return state["progress"]["tickers"].setdefault(ticker, {"stages": [], "status": "running"})

    def emit(ev: dict) -> None:
        e = ev.get("event")
        with lock:  # emit is called from many ticker threads at once
            if e == "ticker_start":
                _tp(ev["ticker"])
            elif e == "stage":
                _tp(ev["ticker"])["stages"].append(ev["stage"])
            elif e == "ticker_done":
                _tp(ev["ticker"])["status"] = "done"
                state["results"].append({k: ev[k] for k in ("ticker", "signal", "reports", "plan", "cost", "shares")})
            elif e == "ticker_error":
                _tp(ev["ticker"])["status"] = "error"
                state["results"].append({"ticker": ev["ticker"], "error": ev["error"]})
            elif e == "autofix":
                state["autofix"] = ev["fixes"]
            elif e == "invalid":
                state["invalid"] = ev["resolutions"]
            elif e == "fatal":
                state["error"] = ev["error"]

    def job() -> None:
        try:
            _worker(req, emit, state["_cancel"])
        except Exception as exc:  # noqa: BLE001
            state["error"] = str(exc)
        finally:
            state["done"] = True
            state["status"] = "done"

    threading.Thread(target=job, daemon=True).start()
    return rid


def get_run(rid: str) -> dict | None:
    """Serializable snapshot of a run (progress + results-so-far), or None."""
    st = _RUNS.get(rid)
    if st is None:
        return None
    return {k: v for k, v in st.items() if not k.startswith("_")}


def cancel_run(rid: str) -> bool:
    st = _RUNS.get(rid)
    if st is None:
        return False
    st["_cancel"].set()
    return True


# --- Consensus mode: sample the analysis N times and report the distribution --
# A single multi-agent run is one stochastic draw — same inputs, minutes apart,
# can flip Overweight↔Hold. Running the whole pipeline N times and aggregating
# turns that noise into a readable distribution (vote split + median target/stop
# band) so the decision rests on the consensus, not one lucky/unlucky draw.

def _analyze_draw(ticker: str, date: str, config: dict, cancel, price) -> dict:
    """One independent analysis draw → {signal, target, stop}. No report writes;
    consensus cares about the distribution, not archiving N copies."""
    asset_type = _asset_type(ticker)
    ta = TradingAgentsGraph(debug=False, config=config)
    with _MEM_LOCK:
        try:
            ta._resolve_pending_entries(ticker)
        except Exception:  # noqa: BLE001
            pass
        past_context = ta.memory_log.get_past_context(ticker)
    ic = ta.resolve_instrument_context(ticker, asset_type)
    ic = _with_live_price(ic, ticker, price, source="fetched")
    init_state = ta.propagator.create_initial_state(
        ticker, date, asset_type=asset_type, past_context=past_context, instrument_context=ic)
    args = ta.propagator.get_graph_args()
    final_state: dict = {}
    for chunk in ta.graph.stream(init_state, **args):
        if cancel.is_set():
            raise _Cancelled()
        final_state.update(chunk)
    signal = ta.process_signal(final_state.get("final_trade_decision", ""))
    plan = plan_mod.build_plan(signal, ticker, None, None, final_state, price=price)
    # Keep this draw's full report chain too: consensus attaches ONE representative
    # draw's reports so the card can show the reasoning, not just the vote split.
    return {"signal": signal, "target": plan.get("target"), "stop": plan.get("stop"),
            "reports": _reports_payload(final_state)}


def _camp(sig) -> str:
    """Bucket a signal into a direction camp: "bull" (Buy/Overweight), "bear"
    (Sell/Underweight), or "neutral" (Hold/None/anything else)."""
    s = (sig or "").strip().upper()
    if s in ("BUY", "OVERWEIGHT"):
        return "bull"
    if s in ("SELL", "UNDERWEIGHT"):
        return "bear"
    return "neutral"


def _aggregate_consensus(ticker: str, draws: list[dict], price) -> dict:
    """Fold N draws into a vote split + median/lo/hi bands for target and stop."""
    sigs = [d["signal"] for d in draws if d.get("signal")]
    votes = Counter(sigs)
    modal, modal_ct = (votes.most_common(1)[0] if votes else ("N/A", 0))
    modal_camp = _camp(modal)

    def _plausible(d: dict, key: str) -> bool:
        # Drop levels wildly off the price (a misparsed $2 "target" for a $328
        # stock) so one bad draw can't drag the median band to nonsense.
        v = d.get(key)
        if v is None:
            return False
        if price and not (0.1 * price <= v <= 10 * price):
            return False
        # Directional sanity, matching how plan.py's order ladder actually uses
        # these numbers: a Buy/Overweight call's target should sit above price
        # (upside) and its stop below (protective, entry-side); a Sell/
        # Underweight call's target AND stop should both sit below price (a
        # downside objective, then a closer breakdown-confirmation level to
        # trim the rest). A model sometimes writes "Stop Loss" to mean
        # "level where my short thesis is proven wrong" (naturally above
        # price for a bearish call) — a valid concept, just not what this
        # app's stop field means, so treat it as unparsed rather than show a
        # stop above the target for a Sell/Underweight row.
        if not price:
            return True
        camp = _camp(d.get("signal"))
        if key == "target":
            if camp == "bull" and v <= price:
                return False
            if camp == "bear" and v >= price:
                return False
        elif key == "stop" and camp in ("bull", "bear") and v >= price:
            return False
        return True

    def band(key: str):
        # Only pool a draw's target/stop if its OWN signal is in the same
        # direction camp as the modal signal — otherwise a lone Hold draw's
        # (direction-unfiltered) stop can leak into an Overweight-modal band
        # and drag the range across the current price, which reads as "the
        # stop is above the target" even though the two numbers come from
        # unrelated calls. A band represents "the levels for acting on the
        # modal signal", not "whatever any draw happened to mention".
        xs = sorted(d[key] for d in draws if _camp(d.get("signal")) == modal_camp and _plausible(d, key))
        if not xs:
            return None
        return {"median": round(statistics.median(xs), 2),
                "lo": round(min(xs), 2), "hi": round(max(xs), 2), "n": len(xs)}

    return {
        "ticker": ticker,
        "n": len(sigs),
        "price": price,
        "votes": dict(votes),
        "modal_signal": modal,
        "agreement": round(modal_ct / len(sigs), 2) if sigs else 0.0,
        "target": band("target"),
        "stop": band("stop"),
        "signals": sigs,  # per-draw, in completion order
    }


def _finish_ticker(ticker: str, draws: list[dict], px, pos) -> dict:
    """Fold one ticker's draws into a consensus dict + a position-aware order
    ladder (modal signal + MEDIAN target/stop, sized to the holding)."""
    c = _aggregate_consensus(ticker, draws, px)
    # Attach ONE representative draw's full report chain (the one whose signal
    # matches the modal, else the first with reports) so the card can show the
    # reasoning behind the consensus — a representative single run, not a merge.
    modal = c.get("modal_signal")
    rep = (next((d for d in draws if d.get("signal") == modal and d.get("reports")), None)
           or next((d for d in draws if d.get("reports")), None))
    c["reports"] = rep.get("reports") if rep else None
    # Concrete, position-aware order ladder from the modal signal + median
    # target/stop — so consensus answers "buy how much, at what price".
    if c["n"] and c.get("modal_signal") not in (None, "N/A"):
        c["plan"] = plan_mod.build_plan(
            c["modal_signal"], ticker,
            getattr(pos, "cost", None), getattr(pos, "shares", None), {},
            budget=getattr(pos, "budget", None), price=px,
            target=(c["target"] or {}).get("median"),
            stop=(c["stop"] or {}).get("median"))
    return c


def start_consensus(req: AnalyzeRequest, n: int) -> str:
    """Kick off N independent analysis draws for EVERY ticker in `req`; return a run id.

    Poll get_run(rid): state has kind="consensus", progress={n, tickers:{TK:{done,n}}},
    and a `consensus` LIST — one aggregated dict per ticker, appended as each
    ticker's draws all land. Each carries a `plan` built from the modal signal +
    MEDIAN target/stop, sized to that row's holding (cost/shares/budget), so the
    owner gets concrete order prices — not just a vote split.
    """
    n = max(1, min(int(n), 9))  # cap draws-per-ticker to keep cost bounded
    # Dedupe by symbol (last row wins), preserving first-seen order.
    raw_positions: dict[str, object] = {}
    for p in req.positions:
        tk = (p.ticker or "").strip().upper()
        if tk:
            raw_positions[tk] = p
    raw_tickers = list(raw_positions.keys())
    rid = uuid.uuid4().hex[:12]
    state: dict = {
        "status": "running", "kind": "consensus",
        # tickers populated once resolution finishes (below) — mirrors start_run,
        # which also starts with an empty tickers map and fills it as work lands.
        "progress": {"n": n, "tickers": {}},
        "consensus": [], "autofix": None, "invalid": None, "error": None, "done": False,
        "_cancel": threading.Event(),
    }
    _RUNS[rid] = state

    def job() -> None:
        try:
            positions, tickers = raw_positions, raw_tickers
            if req.validate_tickers and tickers:
                # Auto-suffix bare A-share codes (e.g. 688825 -> 688825.SS) same as
                # the normal run path — otherwise yfinance can't find the bare code
                # and every draw fails ("possibly delisted; no timezone found").
                resolutions = resolve_all(tickers)
                bad = [r for r in resolutions if not r["ok"]]
                if bad:
                    state["invalid"] = resolutions
                    return
                new_positions: dict[str, object] = {}
                new_tickers = []
                for r in resolutions:
                    sym = r["resolved"]
                    new_positions[sym] = positions.get(r["input"])
                    new_tickers.append(sym)
                positions, tickers = new_positions, new_tickers
                fixes = [{"from": r["input"], "to": r["resolved"]} for r in resolutions if r["note"] == "fixed"]
                if fixes:
                    state["autofix"] = fixes
            if not tickers:
                return
            state["progress"]["tickers"] = {tk: {"done": 0, "n": n} for tk in tickers}

            config = _build_config(req)
            cancel = state["_cancel"]
            # One shared live price per ticker (user override wins), reused by all
            # of that ticker's draws + its plan.
            prices = {tk: (getattr(positions[tk], "price", None)
                           if getattr(positions[tk], "price", None) is not None
                           else plan_mod.live_price(tk))
                      for tk in tickers}
            draws: dict[str, list[dict]] = {tk: [] for tk in tickers}
            done_tickers: set[str] = set()
            lock = threading.Lock()
            # Flatten to N draws × M tickers and share ONE bounded worker pool, so
            # total cost stays capped regardless of how many rows the user has.
            tasks = [tk for tk in tickers for _ in range(n)]
            workers = min(len(tasks), _MAX_PARALLEL) or 1
            with ThreadPoolExecutor(max_workers=workers) as ex:
                fut_tk = {ex.submit(_analyze_draw, tk, req.date, config, cancel, prices[tk]): tk
                          for tk in tasks}
                for f in as_completed(fut_tk):
                    tk = fut_tk[f]
                    try:
                        draws[tk].append(f.result())
                    except _Cancelled:
                        pass
                    except Exception as e:  # noqa: BLE001 — a failed draw shouldn't sink the run
                        draws[tk].append({"signal": None, "error": str(e)})
                    with lock:
                        state["progress"]["tickers"][tk]["done"] = len(draws[tk])
                        # Publish a ticker's consensus as soon as all its draws land.
                        if len(draws[tk]) >= n and tk not in done_tickers:
                            done_tickers.add(tk)
                            state["consensus"].append(
                                _finish_ticker(tk, draws[tk], prices[tk], positions[tk]))
            # Safety net: publish any ticker left short by cancellation.
            with lock:
                for tk in tickers:
                    if tk not in done_tickers and draws[tk]:
                        done_tickers.add(tk)
                        state["consensus"].append(
                            _finish_ticker(tk, draws[tk], prices[tk], positions[tk]))
        except Exception as exc:  # noqa: BLE001
            state["error"] = str(exc)
        finally:
            state["done"] = True
            state["status"] = "done"

    threading.Thread(target=job, daemon=True).start()
    return rid


# --- Load previously-saved reports from disk (no re-run) ---------------------
_REPORTS_DIR = Path.home() / ".tradingagents" / "logs" / "reports"

# Map each UI report key to the file the pipeline saved it under.
_FILE_MAP = {
    "market_report": "1_analysts/market.md",
    "sentiment_report": "1_analysts/sentiment.md",
    "news_report": "1_analysts/news.md",
    "fundamentals_report": "1_analysts/fundamentals.md",
    "investment_plan": "2_research/manager.md",
    "trader_investment_plan": "3_trading/trader.md",
    "final_trade_decision": "5_portfolio/decision.md",
    "bull_history": "2_research/bull.md",
    "bear_history": "2_research/bear.md",
    "risk_risky": "4_risk/aggressive.md",
    "risk_safe": "4_risk/conservative.md",
    "risk_neutral": "4_risk/neutral.md",
}


def _write_position(report_path, cost, shares, budget, price=None) -> None:
    """Snapshot the holdings AND the price used for a run, so history reproduces
    it faithfully instead of re-fetching a drifting live price on every load.

    ``report_path`` may be the run DIRECTORY or the ``complete_report.md`` file
    inside it — ``save_reports`` returns the latter, so normalise a file path to
    its parent directory (writing ``.../complete_report.md/position.json`` would
    raise NotADirectoryError and silently lose the snapshot — the original bug).
    """
    if not report_path:
        return
    d = Path(report_path)
    if not d.is_dir():
        d = d.parent
    try:
        (d / "position.json").write_text(
            json.dumps({"cost": cost, "shares": shares, "budget": budget, "price": price}),
            encoding="utf-8")
    except Exception:  # noqa: BLE001 — best-effort
        pass


def _read_position(d: Path) -> dict:
    """Read the holdings snapshot saved with a run (empty dict if absent)."""
    fp = d / "position.json"
    if fp.exists():
        try:
            return json.loads(fp.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            return {}
    return {}


def _latest_report_dir(ticker: str, date: str):
    """Most recent saved report dir for ``TICKER`` on ``date`` (YYYY-MM-DD)."""
    prefix = f"{ticker}_{date.replace('-', '')}_"
    if not _REPORTS_DIR.is_dir():
        return None
    cands = sorted(d for d in _REPORTS_DIR.glob(prefix + "*") if d.is_dir())
    return cands[-1] if cands else None


_DIR_RE = re.compile(r"^(.+)_(\d{8})_(\d{6})$")


def _result_from_dir(d, ticker: str, cost, shares, budget, price=None) -> dict:
    """Rebuild one TickerResult-shaped dict from a saved report directory."""
    from tradingagents.agents.utils.rating import parse_rating

    reports = {"company_of_interest": ticker}
    for key, rel in _FILE_MAP.items():
        fp = d / rel
        reports[key] = fp.read_text(encoding="utf-8") if fp.exists() else ""
    signal = parse_rating(reports["final_trade_decision"])
    plan = plan_mod.build_plan(signal, ticker, cost, shares, reports, budget=budget, price=price)
    return {"ticker": ticker, "signal": signal, "reports": reports,
            "plan": plan, "cost": cost, "shares": shares}


def load_disk_results(req: AnalyzeRequest) -> list[dict]:
    """Rebuild results from the LATEST saved report for each holding on the date."""
    out: list[dict] = []
    for p in req.positions:
        tk = (p.ticker or "").strip().upper()
        if not tk:
            continue
        d = _latest_report_dir(tk, req.date)
        if d is None:
            out.append({"ticker": tk, "error": f"no saved report for {req.date}"})
            continue
        out.append(_result_from_dir(d, tk, p.cost, p.shares, p.budget, p.price))
    return out


def load_run_result(run: str, cost=None, shares=None, budget=None) -> dict:
    """Load one SPECIFIC saved run by its directory name (e.g. NVDA_20260709_181500).

    If the caller passes no holdings, restore the snapshot saved with that run so
    history faithfully reflects the holdings analyzed at the time.
    """
    d = _REPORTS_DIR / run
    if not d.is_dir():
        return {"ticker": run, "error": f"run '{run}' not found"}
    price = None
    if cost is None and shares is None and budget is None:
        snap = _read_position(d)
        cost, shares, budget = snap.get("cost"), snap.get("shares"), snap.get("budget")
        price = snap.get("price")  # frozen run-time price; None on pre-fix runs → live fallback
    m = _DIR_RE.match(run)
    ticker = m.group(1) if m else run
    res = _result_from_dir(d, ticker, cost, shares, budget, price=price)
    # Attach the current live price so the UI can flag a stale history load (frozen
    # plan price vs. where the market is now) and nudge a re-run — without touching
    # the frozen numbers or re-running the analysis.
    plan = res.get("plan")
    if isinstance(plan, dict) and plan.get("price") is not None:
        plan["live_price"] = plan_mod.live_price(ticker)
    return res


def recent_history(limit: int = 3) -> list[dict]:
    """Most recent saved analyses across all tickers: {ticker, date, time, signal}."""
    from tradingagents.agents.utils.rating import parse_rating

    if not _REPORTS_DIR.is_dir():
        return []
    entries = []
    for d in _REPORTS_DIR.iterdir():
        m = _DIR_RE.match(d.name)
        if d.is_dir() and m:
            entries.append((m.group(2), m.group(3), m.group(1), d))  # (ymd, hms, ticker, dir)
    entries.sort(reverse=True)  # newest first (fixed-width date/time strings sort lexically)
    out = []
    for ymd, hms, ticker, d in entries[:limit]:
        dec = d / "5_portfolio" / "decision.md"
        signal = parse_rating(dec.read_text(encoding="utf-8")) if dec.exists() else ""
        out.append({
            "ticker": ticker,
            "date": f"{ymd[:4]}-{ymd[4:6]}-{ymd[6:]}",
            "time": f"{hms[:2]}:{hms[2:4]}",
            "signal": signal,
            "run": d.name,
        })
    return out
