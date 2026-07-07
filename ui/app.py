"""Streamlit UI for TradingAgents.

A thin front-end over ``TradingAgentsGraph``: it takes one or more tickers, a
date, and a model configuration, streams each LangGraph run, and renders the
per-agent markdown reports plus a summary table across all tickers.

Run it with:

    streamlit run ui/app.py

Configuration (LLM provider, models, backend URL, API keys) is read from your
``.env`` exactly like the CLI — the sidebar overrides ticker(s), date, models,
depth, and language per run.

The language switcher drives both the UI chrome (via the ``TR`` table) and the
report output language (via the framework's ``output_language`` config), so the
interface is never a mix of English and Chinese.
"""

from __future__ import annotations

import datetime as _dt
import re

import streamlit as st

# Importing the package triggers .env loading (see tradingagents/__init__.py),
# so provider keys / TRADINGAGENTS_* overrides are picked up before we read
# DEFAULT_CONFIG below.
import tradingagents  # noqa: F401
from tradingagents.default_config import DEFAULT_CONFIG
from tradingagents.graph.trading_graph import TradingAgentsGraph

# Report state-keys, in pipeline order, with the emoji used in each tab label.
STAGE_ORDER: list[tuple[str, str]] = [
    ("market_report", "📈"),
    ("sentiment_report", "💬"),
    ("news_report", "📰"),
    ("fundamentals_report", "📊"),
    ("investment_plan", "🧭"),
    ("trader_investment_plan", "💼"),
    ("final_trade_decision", "🎯"),
]
# Tabs show every report except the final decision (rendered on its own below).
REPORT_STAGES = STAGE_ORDER[:-1]

# Dropdown suggestions for the tickers list. Users can still type any symbol
# (accept_new_options), so this is just a convenience shortlist across markets.
TICKER_SUGGESTIONS = [
    "NVDA", "AAPL", "MSFT", "TSLA",          # US
    "600519.SS", "600522.SS", "000001.SZ",   # A-shares (Shanghai / Shenzhen)
    "0700.HK", "7203.T", "BTC-USD",          # HK / Tokyo / crypto
]

# Trader/PM action → (emoji, Streamlit color) for the decision banner + summary.
_ACTION_STYLE = {
    "BUY": ("🟢", "normal"),
    "OVERWEIGHT": ("🟢", "normal"),
    "HOLD": ("🟡", "off"),
    "SELL": ("🔴", "inverse"),
    "UNDERWEIGHT": ("🔴", "inverse"),
}


def _signal_emoji(signal: str) -> str:
    return _ACTION_STYLE.get((signal or "").strip().upper(), ("⚪", "off"))[0]


# UI string table, keyed by language. output_language is the value handed to the
# framework config for report generation.
TR = {
    "English": {
        "output_language": "English",
        "caption": "Multi-agent LLM trading analysis. Configuration (provider, "
                   "models, API keys) comes from your `.env`; override per-run below.",
        "run_settings": "Run settings",
        "tickers": "Tickers",
        "tickers_help": "Type a ticker and press Enter to add it to the list, or pick "
                        "from the dropdown. e.g. NVDA, 600519.SS, 0700.HK, BTC-USD. "
                        "Chinese A-shares need a suffix: Shanghai .SS / Shenzhen .SZ.",
        "date": "Analysis date",
        "language": "Language / 语言",
        "language_help": "Language of the interface and the analyst reports. "
                         "Internal agent debate stays in English for reasoning quality.",
        "model_header": "Model (defaults from .env)",
        "provider": "LLM provider",
        "deep_model": "Deep-think model",
        "quick_model": "Quick-think model",
        "backend_url": "Backend URL",
        "depth_header": "Depth",
        "fast_mode": "⚡ Fast mode (1 round)",
        "fast_mode_help": "Force debate & risk rounds to 1 for a quick scan — much "
                          "faster per ticker, less deliberation. Overrides the sliders.",
        "debate_rounds": "Debate rounds",
        "risk_rounds": "Risk-discussion rounds",
        "run": "▶️ Run analysis",
        "validate": "🔍 Validate tickers",
        "validate_before": "Validate tickers before running",
        "validating": "Validating tickers…",
        "res_input": "Input",
        "res_resolved": "Resolved",
        "res_name": "Company",
        "res_status": "Status",
        "res_ok": "✅ valid",
        "res_fixed": "✅ auto-suffixed",
        "res_unverified": "⚠️ unverified (network)",
        "res_bad": "❌ not found",
        "autofix_note": "Auto-corrected to a valid symbol: {fixes}",
        "invalid_stop": "Some tickers weren't found on Yahoo (likely typos) — fix "
                        "them per the table and run again. A-shares usually just "
                        "need a suffix: Shanghai `.SS` / Shenzhen `.SZ`.",
        "need_ticker": "Please enter at least one ticker.",
        "batch_note": "Analyzing **{n}** ticker(s) as of **{date}** via `{provider}` / "
                      "`{model}`. They run one at a time — this can take several "
                      "minutes each.",
        "no_refresh": "⏳ Keep this tab open and **do not refresh** while running — "
                      "refreshing restarts the session and cancels it. Completed "
                      "reports are also saved to disk.",
        "analyzing_one": "Analyzing {ticker} ({i}/{n})…",
        "ticker_done": "✅ {ticker} → {signal}",
        "ticker_failed": "❌ {ticker} failed: {err}",
        "failed": "Analysis failed: {err}",
        "save_failed": "Analysis succeeded but saving reports/memory failed: {err}",
        "saved_to": "📁 Reports saved to `{path}`",
        "prompt_start": "Enter one or more tickers and a date in the sidebar, then "
                        "click **Run analysis**.",
        "status_running": "Running…",
        "status_complete": "All done — {n} ticker(s) analyzed",
        "ready": "✅ **{agent}** — {label} ready",
        "summary": "📋 Summary",
        "col_ticker": "Ticker",
        "col_company": "Company",
        "col_signal": "Signal",
        "col_status": "Status",
        "ok": "OK",
        "error": "Error",
        "decision": "Decision",
        "signal": "Signal",
        "full_decision": "Full final decision text",
        "empty": "_(empty)_",
        "research_debate": "🐂🐻 Research debate (bull vs bear)",
        "bull_case": "Bull case",
        "bear_case": "Bear case",
        "risk_debate": "⚖️ Risk debate",
        "roles": {"risky": "Risky", "safe": "Safe", "neutral": "Neutral"},
        "stages": {
            "market_report": ("Market / Technical", "Market Analyst"),
            "sentiment_report": ("Sentiment", "Sentiment Analyst"),
            "news_report": ("News", "News Analyst"),
            "fundamentals_report": ("Fundamentals", "Fundamentals Analyst"),
            "investment_plan": ("Research Plan", "Research Manager"),
            "trader_investment_plan": ("Trader Proposal", "Trader"),
            "final_trade_decision": ("Final Decision", "Portfolio Manager"),
        },
    },
    "中文": {
        "output_language": "简体中文",
        "caption": "多智能体 LLM 交易分析。配置(provider、模型、API 密钥)来自你的 "
                   "`.env`;下方可按次覆盖。",
        "run_settings": "运行设置",
        "tickers": "证券代码(可多个)",
        "tickers_help": "输入一个代码按回车即可加入列表,或从下拉里选,例如 NVDA、"
                        "600519.SS、0700.HK、BTC-USD。A 股需带交易所后缀:"
                        "上海 .SS / 深圳 .SZ。",
        "date": "分析日期",
        "language": "Language / 语言",
        "language_help": "界面和分析报告的语言。内部智能体辩论保持英文以保证推理质量。",
        "model_header": "模型(默认来自 .env)",
        "provider": "LLM 提供方",
        "deep_model": "深度思考模型",
        "quick_model": "快速思考模型",
        "backend_url": "后端地址",
        "depth_header": "分析深度",
        "fast_mode": "⚡ 快速模式(1 轮)",
        "fast_mode_help": "把多空/风险辩论都强制设为 1 轮,快速扫描 —— 每只快很多,"
                          "但推敲更少。会覆盖下面的滑块。",
        "debate_rounds": "多空辩论轮数",
        "risk_rounds": "风险辩论轮数",
        "run": "▶️ 开始分析",
        "validate": "🔍 校验代码",
        "validate_before": "运行前先校验代码",
        "validating": "正在校验代码…",
        "res_input": "输入",
        "res_resolved": "解析为",
        "res_name": "公司",
        "res_status": "状态",
        "res_ok": "✅ 有效",
        "res_fixed": "✅ 已自动补后缀",
        "res_unverified": "⚠️ 未校验(网络)",
        "res_bad": "❌ 未找到",
        "autofix_note": "已自动修正为有效代码:{fixes}",
        "invalid_stop": "有代码在 Yahoo 上未找到(很可能是敲错了)—— 请对照下表修正后"
                        "重跑。A 股通常只是缺后缀:上海 `.SS` / 深圳 `.SZ`。",
        "need_ticker": "请至少输入一个证券代码。",
        "batch_note": "将分析 **{n}** 只标的(日期 **{date}**),使用 `{provider}` / "
                      "`{model}`。逐个依次运行 —— 每只可能需要几分钟。",
        "no_refresh": "⏳ 运行期间请保持本页打开、**不要刷新** —— 刷新会重启会话并中断"
                      "运行。完成的报告也会保存到磁盘。",
        "analyzing_one": "正在分析 {ticker}({i}/{n})…",
        "ticker_done": "✅ {ticker} → {signal}",
        "ticker_failed": "❌ {ticker} 分析失败:{err}",
        "failed": "分析失败:{err}",
        "save_failed": "分析成功,但保存报告/记忆失败:{err}",
        "saved_to": "📁 报告已保存至 `{path}`",
        "prompt_start": "在左侧填入一个或多个证券代码和日期,然后点击 **开始分析**。",
        "status_running": "运行中…",
        "status_complete": "全部完成 —— 共分析 {n} 只",
        "ready": "✅ **{agent}** —— {label} 已就绪",
        "summary": "📋 汇总",
        "col_ticker": "代码",
        "col_company": "公司",
        "col_signal": "信号",
        "col_status": "状态",
        "ok": "成功",
        "error": "失败",
        "decision": "决策",
        "signal": "信号",
        "full_decision": "完整最终决策文本",
        "empty": "_(空)_",
        "research_debate": "🐂🐻 研究辩论(多头 vs 空头)",
        "bull_case": "多头观点",
        "bear_case": "空头观点",
        "risk_debate": "⚖️ 风险辩论",
        "roles": {"risky": "激进", "safe": "保守", "neutral": "中立"},
        "stages": {
            "market_report": ("市场/技术面", "市场分析师"),
            "sentiment_report": ("情绪面", "情绪分析师"),
            "news_report": ("新闻面", "新闻分析师"),
            "fundamentals_report": ("基本面", "基本面分析师"),
            "investment_plan": ("研究计划", "研究经理"),
            "trader_investment_plan": ("交易员提案", "交易员"),
            "final_trade_decision": ("最终决策", "组合经理"),
        },
    },
}


def _detect_asset_type(ticker: str) -> str:
    """Match the CLI's crypto heuristic: ``-USD`` pairs run the crypto pipeline."""
    return "crypto" if ticker.strip().upper().endswith("-USD") else "stock"


def _has(state: dict, key: str) -> bool:
    """A report key counts as done once it holds non-empty content."""
    val = state.get(key)
    return bool(val) and str(val).strip() != ""


def _parse_tickers(raw: str) -> list[str]:
    """Split a free-form tickers box into a de-duplicated, ordered list.

    Accepts newlines, commas, semicolons, or whitespace as separators so users
    can paste a list however they have it.
    """
    seen, out = set(), []
    for tok in raw.replace(",", " ").replace(";", " ").split():
        sym = tok.strip().upper()
        if sym and sym not in seen:
            seen.add(sym)
            out.append(sym)
    return out


def _yahoo_check(s: str):
    """Return {name} if Yahoo has a live price for ``s``, else None.

    None is ambiguous — it means either "no such symbol" OR "couldn't reach
    Yahoo". Callers disambiguate with a canary (see _resolve_ticker). Not cached:
    caching a transient network failure would wrongly flag valid tickers as
    missing for the whole TTL.
    """
    import yfinance as yf
    try:
        last = getattr(yf.Ticker(s).fast_info, "last_price", None)
        if last is None or not (float(last) > 0):
            return None
        name = ""
        try:
            name = yf.Ticker(s).info.get("shortName") or ""
        except Exception:  # noqa: BLE001 — name is best-effort
            pass
        return {"name": name}
    except Exception:  # noqa: BLE001
        return None


def _resolve_ticker(sym: str) -> dict:
    """Validate a ticker against Yahoo, auto-fixing bare A-share codes.

    Returns ``{ok, resolved, name, note}``:
    - valid symbol → ``ok, note=""``
    - bare 6-digit A-share code resolved by adding ``.SS``/``.SZ`` → ``note="fixed"``
    - couldn't resolve AND a known-good canary also fails (Yahoo unreachable) →
      ``ok=True, note="unverified"`` so a network blip never blocks a real ticker
    - couldn't resolve while the canary works (genuine typo) → ``ok=False``
    """
    hit = _yahoo_check(sym)
    if hit:
        return {"ok": True, "resolved": sym, "name": hit["name"], "note": ""}

    # Bare 6-digit code → most likely a missing exchange suffix. Try the more
    # likely one first by the standard board-prefix rule, but verify with data.
    if re.fullmatch(r"\d{6}", sym):
        order = [".SS", ".SZ"] if sym[0] in "69" else [".SZ", ".SS"]
        for suf in order:
            hit = _yahoo_check(sym + suf)
            if hit:
                return {"ok": True, "resolved": sym + suf, "name": hit["name"], "note": "fixed"}

    # Fail-open: if even a canary that always exists can't be fetched, this is a
    # network/proxy problem, not a bad ticker — let it through unverified.
    if _yahoo_check("AAPL") is None:
        return {"ok": True, "resolved": sym, "name": "", "note": "unverified"}

    return {"ok": False, "resolved": None, "name": "", "note": "missing"}


def _resolve_all(tickers: list[str]) -> list[dict]:
    return [{"input": s, **_resolve_ticker(s)} for s in tickers]


def _render_resolution(resolutions: list[dict], t: dict) -> None:
    status_txt = {
        "": t["res_ok"], "fixed": t["res_fixed"],
        "unverified": t["res_unverified"], "missing": t["res_bad"],
    }
    rows = [{
        t["res_input"]: r["input"],
        t["res_resolved"]: r["resolved"] or "—",
        t["res_name"]: r["name"] or "",
        t["res_status"]: status_txt[r["note"] if r["ok"] else "missing"],
    } for r in resolutions]
    st.table(rows)


def _build_config(overrides: dict) -> dict:
    config = DEFAULT_CONFIG.copy()
    config.update(overrides)
    return config


def run_analysis(ticker: str, trade_date: str, config: dict, t: dict, status) -> tuple[dict, str, object]:
    """Stream one ticker's graph run, reporting progress into ``status``.

    Returns (final_state, signal, saved_path). Rendering of the reports is left
    to the caller (see _render_ticker_result) so results persist across reruns.
    """
    ta = TradingAgentsGraph(debug=False, config=config)
    asset_type = _detect_asset_type(ticker)

    # Best-effort reflection on prior runs for this ticker (same as propagate()).
    try:
        ta._resolve_pending_entries(ticker)
    except Exception:  # noqa: BLE001
        pass

    past_context = ta.memory_log.get_past_context(ticker)
    instrument_context = ta.resolve_instrument_context(ticker, asset_type)
    init_state = ta.propagator.create_initial_state(
        ticker,
        trade_date,
        asset_type=asset_type,
        past_context=past_context,
        instrument_context=instrument_context,
    )
    args = ta.propagator.get_graph_args()

    done: set[str] = set()
    final_state: dict = {}
    for chunk in ta.graph.stream(init_state, **args):
        final_state.update(chunk)
        for key, _emoji in STAGE_ORDER:
            if key in done or not _has(final_state, key):
                continue
            done.add(key)
            label, agent = t["stages"][key]
            status.write(t["ready"].format(agent=agent, label=label))

    signal = ta.process_signal(final_state.get("final_trade_decision", ""))

    # Match propagate()'s side effects so memory log + saved reports stay in sync.
    saved_path = None
    try:
        ta.memory_log.store_decision(
            ticker=ticker,
            trade_date=trade_date,
            final_trade_decision=final_state["final_trade_decision"],
        )
        saved_path = ta.save_reports(final_state, ticker)
    except Exception as exc:  # noqa: BLE001
        st.warning(t["save_failed"].format(err=exc))

    return final_state, signal, saved_path


def _render_decision(signal: str, final_state: dict, t: dict) -> None:
    action = (signal or "").strip().upper()
    emoji, delta_color = _ACTION_STYLE.get(action, ("⚪", "off"))
    st.subheader(t["decision"])
    st.metric(
        label=t["signal"],
        value=f"{emoji} {signal or 'N/A'}",
        delta=final_state.get("company_of_interest", ""),
        delta_color=delta_color,
    )
    with st.expander(t["full_decision"]):
        st.markdown(str(final_state.get("final_trade_decision", "")) or t["empty"])

    inv = final_state.get("investment_debate_state") or {}
    risk = final_state.get("risk_debate_state") or {}
    if inv.get("bull_history") or inv.get("bear_history"):
        with st.expander(t["research_debate"]):
            if inv.get("bull_history"):
                st.markdown(f"**{t['bull_case']}**")
                st.markdown(str(inv["bull_history"]))
            if inv.get("bear_history"):
                st.markdown(f"**{t['bear_case']}**")
                st.markdown(str(inv["bear_history"]))
    if risk:
        with st.expander(t["risk_debate"]):
            for role_key in ("risky", "safe", "neutral"):
                hist = risk.get(f"{role_key}_history")
                if hist:
                    st.markdown(f"**{t['roles'][role_key]}**")
                    st.markdown(str(hist))


def _render_ticker_result(result: dict, t: dict) -> None:
    """Render one ticker's reports + decision from stored state (rerun-safe)."""
    if result.get("error"):
        st.error(t["ticker_failed"].format(ticker=result["ticker"], err=result["error"]))
        return
    final_state = result["final_state"]
    tabs = st.tabs([f"{emoji} {t['stages'][key][0]}" for key, emoji in REPORT_STAGES])
    for (key, _emoji), tab in zip(REPORT_STAGES, tabs, strict=True):
        with tab:
            content = final_state.get(key)
            st.markdown(str(content) if content and str(content).strip() else t["empty"])
    _render_decision(result["signal"], final_state, t)
    if result.get("saved_path"):
        st.caption(t["saved_to"].format(path=result["saved_path"]))


def _render_summary(results: list[dict], t: dict) -> None:
    st.subheader(t["summary"])
    rows = []
    for r in results:
        if r.get("error"):
            rows.append({
                t["col_ticker"]: r["ticker"],
                t["col_company"]: "",
                t["col_signal"]: "",
                t["col_status"]: f"❌ {t['error']}",
            })
        else:
            sig = r["signal"] or "N/A"
            rows.append({
                t["col_ticker"]: r["ticker"],
                t["col_company"]: (r["final_state"].get("company_of_interest") or ""),
                t["col_signal"]: f"{_signal_emoji(sig)} {sig}",
                t["col_status"]: f"✅ {t['ok']}",
            })
    st.table(rows)


def main() -> None:
    st.set_page_config(page_title="TradingAgents", page_icon="📈", layout="wide")

    lang = st.sidebar.radio(
        TR["English"]["language"],
        options=list(TR.keys()),
        horizontal=True,
        help=TR["English"]["language_help"],
        key="lang",
    )
    t = TR[lang]

    st.title("📈 TradingAgents")
    st.caption(t["caption"])

    with st.sidebar:
        st.header(t["run_settings"])
        # Every input carries a stable, language-independent key. Without it,
        # Streamlit identifies a widget by its (label, position); switching
        # language changes the labels, so it would treat them as new widgets and
        # reset their values — wiping the entered tickers. The fixed key makes
        # the value persist across the language switch.
        tickers_selected = st.multiselect(
            t["tickers"],
            options=TICKER_SUGGESTIONS,
            default=["NVDA"],
            accept_new_options=True,
            help=t["tickers_help"],
            key="tickers",
        )
        trade_date = st.date_input(t["date"], value=_dt.date.today(), key="trade_date")

        st.divider()
        st.subheader(t["model_header"])
        provider = st.text_input(t["provider"], value=str(DEFAULT_CONFIG["llm_provider"]), key="provider")
        deep_model = st.text_input(t["deep_model"], value=str(DEFAULT_CONFIG["deep_think_llm"]), key="deep_model")
        quick_model = st.text_input(t["quick_model"], value=str(DEFAULT_CONFIG["quick_think_llm"]), key="quick_model")
        backend_url = st.text_input(t["backend_url"], value=str(DEFAULT_CONFIG.get("backend_url") or ""), key="backend_url")

        st.divider()
        st.subheader(t["depth_header"])
        fast = st.checkbox(t["fast_mode"], value=False, help=t["fast_mode_help"], key="fast_mode")
        debate_rounds = st.slider(
            t["debate_rounds"], 1, 5, int(DEFAULT_CONFIG["max_debate_rounds"]), disabled=fast, key="debate_rounds"
        )
        risk_rounds = st.slider(
            t["risk_rounds"], 1, 5, int(DEFAULT_CONFIG["max_risk_discuss_rounds"]), disabled=fast, key="risk_rounds"
        )
        # Fast mode wins over the sliders: 1 round each for a quick batch scan.
        if fast:
            debate_rounds = 1
            risk_rounds = 1

        validate_first = st.checkbox(t["validate_before"], value=True, key="validate_first")
        run = st.button(t["run"], type="primary", use_container_width=True)
        validate_btn = st.button(t["validate"], use_container_width=True)

    # Standalone validation: resolve + show the table without running anything.
    if validate_btn:
        tickers = _parse_tickers(" ".join(tickers_selected))
        if not tickers:
            st.error(t["need_ticker"])
            st.stop()
        with st.spinner(t["validating"]):
            resolutions = _resolve_all(tickers)
        _render_resolution(resolutions, t)
        st.stop()

    if run:
        tickers = _parse_tickers(" ".join(tickers_selected))
        if not tickers:
            st.error(t["need_ticker"])
            st.stop()

        # Catch typos before spending minutes per ticker. Bare A-share codes are
        # auto-suffixed; genuine misses stop the run so the user can fix them.
        if validate_first:
            with st.spinner(t["validating"]):
                resolutions = _resolve_all(tickers)
            if any(not r["ok"] for r in resolutions):
                _render_resolution(resolutions, t)
                st.error(t["invalid_stop"])
                st.stop()
            fixes = [f'{r["input"]} → {r["resolved"]}' for r in resolutions if r["note"] == "fixed"]
            tickers = [r["resolved"] for r in resolutions]
            if fixes:
                st.info(t["autofix_note"].format(fixes=", ".join(fixes)))

        overrides = {
            "llm_provider": provider,
            "deep_think_llm": deep_model,
            "quick_think_llm": quick_model,
            "max_debate_rounds": debate_rounds,
            "max_risk_discuss_rounds": risk_rounds,
            "output_language": t["output_language"],
        }
        if backend_url:
            overrides["backend_url"] = backend_url
        config = _build_config(overrides)

        st.info(t["batch_note"].format(n=len(tickers), date=trade_date, provider=provider, model=deep_model))
        st.warning(t["no_refresh"])

        results: list[dict] = []
        status = st.status(t["status_running"], expanded=True)
        for i, ticker in enumerate(tickers, start=1):
            status.update(label=t["analyzing_one"].format(ticker=ticker, i=i, n=len(tickers)))
            try:
                final_state, signal, saved_path = run_analysis(ticker, str(trade_date), config, t, status)
                results.append({"ticker": ticker, "signal": signal,
                                "final_state": final_state, "saved_path": str(saved_path or ""),
                                "error": None})
                status.write(t["ticker_done"].format(ticker=ticker, signal=signal or "N/A"))
            except Exception as exc:  # noqa: BLE001 — one failure shouldn't sink the batch
                results.append({"ticker": ticker, "error": str(exc)})
                status.write(t["ticker_failed"].format(ticker=ticker, err=exc))
        status.update(label=t["status_complete"].format(n=len(tickers)), state="complete")

        st.session_state["results"] = results

    if "results" in st.session_state and st.session_state["results"]:
        results = st.session_state["results"]
        st.divider()
        _render_summary(results, t)
        for r in results:
            emoji = "❌" if r.get("error") else _signal_emoji(r.get("signal", ""))
            title = f"{emoji} {r['ticker']}" + ("" if r.get("error") else f" — {r.get('signal') or 'N/A'}")
            with st.expander(title, expanded=(len(results) == 1)):
                _render_ticker_result(r, t)
    else:
        st.info(t["prompt_start"])


if __name__ == "__main__":
    main()
