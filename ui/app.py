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
    "NVDA", "INTC", "DRAM", "AAPL", "MSFT", "TSLA",  # US
    "600519.SS", "600522.SS", "000001.SZ",   # A-shares (Shanghai / Shenzhen)
    "0700.HK", "7203.T", "BTC-USD",          # HK / Tokyo / crypto
]

# Dropdown universe for the portfolio table — typical, liquid US names. The
# SelectboxColumn restricts entries to this list, which keeps the input clean;
# extend it here if you routinely trade something not shown.
US_STOCKS = [
    "NVDA", "AAPL", "MSFT", "GOOGL", "AMZN", "META", "TSLA", "AMD", "INTC", "AVGO",
    "MU", "QCOM", "TSM", "ORCL", "CRM", "ADBE", "NFLX", "SMCI", "PLTR", "COIN",
    "MRVL", "ARM", "DELL", "JPM", "BAC", "GS", "V", "MA", "DIS", "BA",
    "WMT", "COST", "HD", "KO", "PEP", "MCD", "NKE", "SBUX", "XOM", "CVX",
    "PFE", "JNJ", "LLY", "UNH", "MRK", "T", "VZ", "F", "GM", "UBER",
    "DRAM", "SPY", "QQQ", "IWM", "SMH", "ARKK",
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
        "caption": "Multi-agent LLM trading analysis. Configure your portfolio, "
                   "models, and run comprehensive analysis.",
        "run_settings": "Run settings",
        "tickers": "Ticker",
        "tickers_help": "Type a ticker and press Enter to add it to the list, or pick "
                        "from the dropdown. e.g. NVDA, 600519.SS, 0700.HK, BTC-USD. "
                        "Chinese A-shares need a suffix: Shanghai .SS / Shenzhen .SZ.",
        "portfolio": "Your portfolio (edit the table, then Run)",
        "portfolio_help": "Add one row per holding: pick the ticker, enter your average "
                          "cost and share count.<br>Leave cost/shares blank if you don't "
                          "hold it yet — you'll still get an entry plan.",
        "pf_tip": "Add/remove rows with the +/🗑 controls. These rows are the tickers to analyze.",
        "pf_add": "＋ Add row",
        "pf_total": "Portfolio total",
        "col_cost": "Cost basis (avg cost)",
        "col_shares": "Shares",
        "col_total": "Total value (USD)",
        "ph_ticker": "Select ticker",
        "ph_cost": "Enter cost",
        "ph_shares": "Enter shares",
        "validate_sub": "Check ticker validity",
        "ready_title": "Ready to analyze",
        "chip1_t": "Multi-agent debate", "chip1_s": "Consensus-driven insights",
        "chip2_t": "Comprehensive analysis", "chip2_s": "Technical, fundamental, risk",
        "chip3_t": "Actionable outputs", "chip3_s": "Plans, risks, and rationale",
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
        "prompt_start": "Fill in the portfolio table above — ticker, cost, and shares — "
                        "then click **▶️ Run analysis**.",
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
        "plan": {
            "header": "📌 Actionable plan (based on your position)",
            "no_price": "Live price unavailable (network/proxy) — showing the analysis "
                        "levels only; re-check prices before ordering.",
            "live": "Live price", "cost": "Your cost", "pnl": "Unrealized P/L",
            "target": "Target", "stop": "Stop / review",
            "c_action": "Action", "c_price": "Price", "c_shares": "Shares", "c_note": "Note",
            "buy_market": "Buy at market (starter)", "buy_limit": "Buy limit",
            "buy_breakout": "Add on breakout (buy-stop)",
            "sell_now": "Sell limit (into strength)", "sell_break": "Sell (on break)",
            "breakout_trigger": "weekly close >", "on_break": "if breaks",
            "by_budget": "per budget",
            "n_shallow": "shallow pullback", "n_support": "near support / above stop",
            "n_confirm": "trend confirmation", "n_starter": "establish core (size to budget)",
            "n_strength": "trim into any bounce", "n_exit": "exit remainder",
            "blended": "If both limits fill, blended cost ≈ ${px}",
            "to_target": "→ upside to target",
            "avoid": "Do **not** chase at the current price — ladder below / wait for confirmation.",
            "note_no_pos": "No holding entered — this is a from-scratch entry plan; size shares to your budget.",
            "no_long": "Bearish rating and you hold none: **avoid / do not go long.**",
            "note_hold": "Neutral rating — **hold**; act only at the target or stop line.",
            "realized": "Realized P/L on this trim ≈ ${v}",
            "keep_note": "Keep {k} shares (~{pct}%) as a watch position.",
            "stop_note": "breach this line → stop adding / reduce and re-review.",
            "disclaimer": "⚠️ Research only, not investment advice. Prices are live quotes — verify before acting.",
        },
    },
    "中文": {
        "output_language": "简体中文",
        "caption": "多智能体 LLM 交易分析。配置你的持仓、模型,一键运行全面分析。",
        "run_settings": "运行设置",
        "tickers": "代码",
        "tickers_help": "输入一个代码按回车即可加入列表,或从下拉里选,例如 NVDA、"
                        "600519.SS、0700.HK、BTC-USD。A 股需带交易所后缀:"
                        "上海 .SS / 深圳 .SZ。",
        "portfolio": "你的持仓(编辑表格后点开始分析)",
        "portfolio_help": "一行一只:选代码、填你的平均成本价和股数。<br>还没买的可留空成本/股数,"
                          "也会给你建仓方案。",
        "pf_tip": "用 +/🗑 增删行。表里的代码就是要分析的标的。",
        "pf_add": "＋ 添加行",
        "pf_total": "组合总市值",
        "col_cost": "成本价(均价)",
        "col_shares": "股数",
        "col_total": "总市值(USD)",
        "ph_ticker": "选择代码",
        "ph_cost": "输入成本",
        "ph_shares": "输入股数",
        "validate_sub": "校验代码有效性",
        "ready_title": "准备就绪",
        "chip1_t": "多智能体辩论", "chip1_s": "共识驱动的洞察",
        "chip2_t": "全面分析", "chip2_s": "技术 / 基本面 / 风险",
        "chip3_t": "可执行结论", "chip3_s": "方案、风险与依据",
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
        "prompt_start": "在上方持仓表里选好标的、填成本价与股数,然后点 **▶️ 开始分析**。",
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
        "plan": {
            "header": "📌 可执行结论(结合你的持仓)",
            "no_price": "实时价格获取失败(网络/代理)—— 仅显示分析给出的价位,下单前请自行核对。",
            "live": "现价", "cost": "你的成本", "pnl": "浮动盈亏",
            "target": "目标价", "stop": "止损/复核线",
            "c_action": "动作", "c_price": "挂单价", "c_shares": "股数", "c_note": "说明",
            "buy_market": "现价建底仓", "buy_limit": "限价买入",
            "buy_breakout": "突破加仓(买入止损单)",
            "sell_now": "限价减仓(逢强)", "sell_break": "跌破减仓",
            "breakout_trigger": "周线收盘站上", "on_break": "跌破",
            "by_budget": "按预算",
            "n_shallow": "浅回调接", "n_support": "近支撑/止损上方",
            "n_confirm": "趋势确认后追", "n_starter": "建底仓(股数按预算)",
            "n_strength": "逢反弹卖出", "n_exit": "清掉剩余",
            "blended": "两笔限价单若都成交,加仓后均价约 ${px}",
            "to_target": "→ 到目标价空间",
            "avoid": "**不要**在现价追高 —— 往下挂单接 / 等突破确认再上。",
            "note_no_pos": "你未填该标的持仓 —— 以下为从零建仓的建议,股数请按你的预算自定。",
            "no_long": "评级看空且你无持仓:**回避,不建议做多。**",
            "note_hold": "评级中性 —— **持有观察**,到目标价或止损线再动手。",
            "realized": "本次减仓兑现盈亏约 ${v}",
            "keep_note": "保留 {k} 股(约 {pct}%)作为观察仓。",
            "stop_note": "跌破此线 → 停止加仓 / 减仓并重新复核。",
            "disclaimer": "⚠️ 研究参考,非投资建议。价格为实时报价,操作前请自行核对。",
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
    _render_action_plan(result["signal"], final_state, result.get("cost"), result.get("shares"), t)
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


@st.cache_data(ttl=300, show_spinner=False)
def _live_price(ticker: str):
    """Latest price from Yahoo, cached 5 min. None on any failure."""
    import yfinance as yf
    try:
        v = getattr(yf.Ticker(ticker).fast_info, "last_price", None)
        return round(float(v), 2) if v and float(v) > 0 else None
    except Exception:  # noqa: BLE001
        return None


def _num_after(text: str, keywords: list[str]):
    """First number following any of ``keywords`` in ``text`` (label-tolerant)."""
    for kw in keywords:
        m = re.search(re.escape(kw) + r"[^0-9\-]{0,12}(-?[0-9]+(?:\.[0-9]+)?)", text, re.I)
        if m:
            try:
                return float(m.group(1))
            except ValueError:
                continue
    return None


def _build_orders(action: str, price: float, cost, shares, target, stop, ph: dict):
    """Turn a signal + the user's position into concrete orders and summary lines.

    Returns (orders, lines, risk_level) where orders is a list of
    (action, price, shares, note) tuples ready for a table.
    """
    orders: list[tuple[str, str, str, str]] = []
    lines: list[str] = []
    have = bool(shares and shares > 0)

    if action in ("BUY", "OVERWEIGHT"):
        l1 = round(price * 0.985, 2)
        l2 = round(max(stop * 1.005, price * 0.95), 2) if (stop and 0 < stop < price) else round(price * 0.95, 2)
        if l2 >= l1:  # keep the ladder strictly descending
            l2 = round(l1 * 0.97, 2)
        brk = round(price * 1.03, 2)
        if have:
            a1, a2, ab = max(1, round(shares * 0.6)), max(1, round(shares * 0.4)), max(1, round(shares * 0.3))
            orders.append((ph["buy_limit"], f"${l1}", str(a1), ph["n_shallow"]))
            orders.append((ph["buy_limit"], f"${l2}", str(a2), ph["n_support"]))
            orders.append((ph["buy_breakout"], f"{ph['breakout_trigger']} ${brk}", str(ab), ph["n_confirm"]))
            if cost:
                blended = (cost * shares + l1 * a1 + l2 * a2) / (shares + a1 + a2)
                line = ph["blended"].format(px=f"{blended:.2f}")
                if target:
                    line += f" {ph['to_target']} {(target / blended - 1) * 100:+.1f}%"
                lines.append("• " + line)
            lines.append("• " + ph["avoid"])
        else:
            orders.append((ph["buy_market"], f"${price}", ph["by_budget"], ph["n_starter"]))
            orders.append((ph["buy_limit"], f"${l2}", ph["by_budget"], ph["n_support"]))
            lines.append("• " + ph["note_no_pos"])
        return orders, lines, stop

    if action in ("SELL", "UNDERWEIGHT"):
        if have:
            pct = 0.70 if action == "SELL" else 0.55
            tnow = max(1, round(shares * pct))
            keep = int(round(shares)) - tnow
            sp = round(price * 1.01, 2)
            bp = round(stop, 2) if (stop and stop < price) else round(price * 0.97, 2)
            orders.append((ph["sell_now"], f"${sp}", str(tnow), ph["n_strength"]))
            if keep > 0:
                orders.append((ph["sell_break"], f"{ph['on_break']} ${bp}", str(keep), ph["n_exit"]))
            if cost:
                lines.append("• " + ph["realized"].format(v=f"{(sp - cost) * tnow:,.0f}"))
            if keep > 0:
                lines.append("• " + ph["keep_note"].format(k=keep, pct=int(keep / shares * 100)))
        else:
            lines.append("• " + ph["no_long"])
        return orders, lines, stop

    lines.append("• " + ph["note_hold"])
    return orders, lines, stop


def _render_action_plan(signal: str, final_state: dict, cost, shares, t: dict) -> None:
    """Render the position-aware, concrete order plan below a ticker's decision."""
    ph = t["plan"]
    ticker = final_state.get("company_of_interest") or ""
    action = (signal or "").strip().upper()
    price = _live_price(ticker)

    st.divider()
    st.markdown(f"### {ph['header']}")

    text = "\n".join(str(final_state.get(k, "")) for k in
                     ("final_trade_decision", "trader_investment_plan", "investment_plan"))
    target = _num_after(text, ["Price Target", "目标价格", "目标价"])
    stop = _num_after(text, ["Stop Loss", "止损"])

    # Top metrics: live price, cost, unrealized P/L, target.
    c = st.columns(4)
    c[0].metric(ph["live"], f"${price}" if price is not None else "—")
    c[1].metric(ph["cost"], f"${cost:.2f}" if cost else "—")
    if cost and shares and price is not None:
        c[2].metric(ph["pnl"], f"${(price - cost) * shares:,.0f}", f"{(price / cost - 1) * 100:+.1f}%")
    else:
        c[2].metric(ph["pnl"], "—")
    c[3].metric(ph["target"], f"${target}" if target else "—")

    if price is None:
        st.info(ph["no_price"])
        return

    orders, lines, risk = _build_orders(action, price, cost, shares, target, stop, ph)
    if orders:
        st.table([{ph["c_action"]: a, ph["c_price"]: p, ph["c_shares"]: s, ph["c_note"]: n}
                  for a, p, s, n in orders])
    for ln in lines:
        st.markdown(ln)
    if risk:
        st.markdown(f"🛑 **{ph['stop']}**: ${risk} — {ph['stop_note']}")
    st.caption(ph["disclaimer"])


# Column width ratios for the portfolio grid: ticker, cost, shares, total, delete.
_PF_COLS = [2.4, 3, 3, 2, 0.6]

_PF_CSS = """
<style>
/* Cleaner number cells: drop the +/- steppers to match the mockup inputs. */
[data-testid="stNumberInput"] button {display:none;}
[data-testid="stNumberInput"] input, div[data-baseweb="select"] {border-radius:8px;}

.pf-badge {display:inline-flex;align-items:center;justify-content:center;
  width:26px;height:26px;border-radius:50%;background:#F5564E;color:#fff;
  font-weight:700;font-size:.85rem;margin-right:10px;flex:0 0 auto;}
.pf-title {font-size:1.3rem;font-weight:700;display:flex;align-items:center;}
.pf-help {color:#8a8f98;font-size:.9rem;margin-top:6px;line-height:1.5;}
.pf-tip {background:#eafaf1;border:1px solid #b7ebc9;color:#217a4b;border-radius:10px;
  padding:12px 14px;font-size:.86rem;line-height:1.4;}
.pf-colhead {color:#6b7280;font-size:.8rem;font-weight:600;text-transform:uppercase;
  letter-spacing:.03em;}
.pf-total {text-align:left;color:#4b5563;padding-top:8px;font-variant-numeric:tabular-nums;}
.pf-grand {font-weight:700;color:#111827;font-size:1.05rem;}
.pf-rowlabel {font-weight:700;padding-top:8px;}

/* "Ready to analyze" card */
.rd-card {display:flex;align-items:center;justify-content:space-between;gap:20px;flex-wrap:wrap;}
.rd-left {display:flex;align-items:center;gap:16px;}
.rd-icon {width:52px;height:52px;border-radius:50%;background:#fdecea;display:flex;
  align-items:center;justify-content:center;font-size:1.4rem;flex:0 0 auto;}
.rd-title {font-size:1.15rem;font-weight:700;}
.rd-chips {display:flex;gap:10px;flex-wrap:wrap;}
.rd-chip {border:1px solid #e5e7eb;border-radius:12px;padding:10px 14px;min-width:150px;
  background:#fff;}
.rd-chip .h {font-weight:600;font-size:.9rem;}
.rd-chip .s {color:#8a8f98;font-size:.78rem;margin-top:2px;}
</style>
"""


def _pf_add_row() -> None:
    st.session_state.pf_rows.append(
        {"id": st.session_state.pf_next_id, "ticker": None, "cost": None, "shares": None})
    st.session_state.pf_next_id += 1


def _pf_del_row(rid: int) -> None:
    st.session_state.pf_rows = [r for r in st.session_state.pf_rows if r["id"] != rid]


def _render_portfolio_card(t: dict):
    """Custom card-styled portfolio editor. Returns (tickers, positions).

    Each row is Ticker (dropdown) · Cost · Shares · live Total value · delete,
    with an Add-row control and a Portfolio-total footer. Row state lives in
    ``st.session_state.pf_rows`` so add/delete survive reruns.
    """
    if "pf_rows" not in st.session_state:
        st.session_state.pf_rows = [
            {"id": 0, "ticker": "NVDA", "cost": 196.60, "shares": 1.0},
            {"id": 1, "ticker": "INTC", "cost": None, "shares": None},
            {"id": 2, "ticker": "DRAM", "cost": None, "shares": None},
        ]
        st.session_state.pf_next_id = 3

    with st.container(border=True):
        head = st.columns([3, 2])
        with head[0]:
            st.markdown(
                f"<div class='pf-title'><span class='pf-badge'>1</span>{t['portfolio']}</div>"
                f"<div class='pf-help'>{t['portfolio_help']}</div>",
                unsafe_allow_html=True)
        with head[1]:
            st.markdown(f"<div class='pf-tip'>💡 {t['pf_tip']}</div>", unsafe_allow_html=True)

        add_row = st.columns([5, 1])
        add_row[1].button(t["pf_add"], on_click=_pf_add_row, key="pf_add_btn", width="stretch")

        hc = st.columns(_PF_COLS)
        for col, key in zip(hc[:4], ("tickers", "col_cost", "col_shares", "col_total"), strict=False):
            col.markdown(f"<div class='pf-colhead'>{t[key]}</div>", unsafe_allow_html=True)

        tickers: list[str] = []
        positions: dict[str, dict] = {}
        grand = 0.0
        for r in st.session_state.pf_rows:
            rid = r["id"]
            c = st.columns(_PF_COLS)
            idx = US_STOCKS.index(r["ticker"]) if r["ticker"] in US_STOCKS else None
            tk = c[0].selectbox(t["tickers"], US_STOCKS, index=idx, key=f"pf_tk_{rid}",
                                label_visibility="collapsed", placeholder=t["ph_ticker"])
            co = c[1].number_input(t["col_cost"], min_value=0.0, value=r["cost"], key=f"pf_co_{rid}",
                                   label_visibility="collapsed", placeholder=t["ph_cost"])
            sh = c[2].number_input(t["col_shares"], min_value=0.0, value=r["shares"], key=f"pf_sh_{rid}",
                                   label_visibility="collapsed", placeholder=t["ph_shares"])
            r["ticker"], r["cost"], r["shares"] = tk, co, sh
            rowval = (co * sh) if (co and sh) else None
            if rowval:
                grand += rowval
            c[3].markdown(
                f"<div class='pf-total'>{('$' + format(rowval, ',.2f')) if rowval else '—'}</div>",
                unsafe_allow_html=True)
            c[4].button("🗑", key=f"pf_del_{rid}", on_click=_pf_del_row, args=(rid,), help="delete row")
            sym = (tk or "").strip().upper()
            if sym and sym not in positions:
                positions[sym] = {"cost": float(co) if co else None, "shares": float(sh) if sh else None}
                tickers.append(sym)

        st.divider()
        fc = st.columns(_PF_COLS)
        fc[0].markdown(f"<div class='pf-rowlabel'>{t['pf_total']}</div>", unsafe_allow_html=True)
        fc[3].markdown(f"<div class='pf-total pf-grand'>${grand:,.2f}</div>", unsafe_allow_html=True)

    return tickers, positions


def _render_ready_card(t: dict) -> None:
    """The 'Ready to analyze' placeholder card shown before any run."""
    chips = "".join(
        f"<div class='rd-chip'><div class='h'>{icon} {t[ht]}</div>"
        f"<div class='s'>{t[st_]}</div></div>"
        for icon, ht, st_ in (
            ("🤝", "chip1_t", "chip1_s"),
            ("📊", "chip2_t", "chip2_s"),
            ("🎯", "chip3_t", "chip3_s"),
        ))
    with st.container(border=True):
        st.markdown(
            f"<div class='rd-card'><div class='rd-left'>"
            f"<div class='rd-icon'>🎯</div>"
            f"<div><div class='rd-title'>{t['ready_title']}</div>"
            f"<div class='pf-help'>{t['prompt_start']}</div></div></div>"
            f"<div class='rd-chips'>{chips}</div></div>",
            unsafe_allow_html=True)


def main() -> None:
    st.set_page_config(page_title="TradingAgents", page_icon="📈", layout="wide")
    st.markdown(_PF_CSS, unsafe_allow_html=True)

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

    # --- Sidebar: run settings only (date, model, depth). Defined before the
    # main-area widgets so provider/date/fast/… are available to the handlers.
    # Every input carries a stable, language-independent key so its value
    # survives a language switch (which changes the label Streamlit keys on).
    with st.sidebar:
        st.header(t["run_settings"])
        trade_date = st.date_input(t["date"], value=_dt.date.today(), key="trade_date")

        st.divider()
        st.subheader(t["model_header"])
        provider = st.text_input(t["provider"], value=str(DEFAULT_CONFIG["llm_provider"]), key="provider")
        deep_model = st.text_input(t["deep_model"], value=str(DEFAULT_CONFIG["deep_think_llm"]), key="deep_model")
        quick_model = st.text_input(t["quick_model"], value=str(DEFAULT_CONFIG["quick_think_llm"]), key="quick_model")
        backend_url = st.text_input(t["backend_url"], value=str(DEFAULT_CONFIG.get("backend_url") or ""), key="backend_url")

        st.divider()
        st.subheader(t["depth_header"])
        fast = st.checkbox(t["fast_mode"], value=True, help=t["fast_mode_help"], key="fast_mode")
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

    # --- Main area: the portfolio card is the primary input. Each row = one
    # holding (ticker dropdown + cost + shares); those rows ARE the tickers to
    # analyze, and cost/shares drive the position-aware plan. Run/Validate sit
    # directly under the card so editing and running are one motion.
    tickers_all, positions_all = _render_portfolio_card(t)

    st.write("")
    b_run, b_val, _ = st.columns([2, 2, 3])
    run = b_run.button(t["run"], type="primary", width="stretch")
    validate_btn = b_val.button(t["validate"], width="stretch", help=t["validate_sub"])

    # Standalone validation: resolve + show the table without running anything.
    if validate_btn:
        if not tickers_all:
            st.error(t["need_ticker"])
            st.stop()
        with st.spinner(t["validating"]):
            resolutions = _resolve_all(tickers_all)
        _render_resolution(resolutions, t)
        st.stop()

    if run:
        tickers = tickers_all
        positions = dict(positions_all)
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
            # Carry each row's cost/shares over to its resolved (possibly suffixed) symbol.
            positions = {r["resolved"]: positions.get(r["input"], {"cost": None, "shares": None})
                         for r in resolutions}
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
            pos = positions.get(ticker, {})
            try:
                final_state, signal, saved_path = run_analysis(ticker, str(trade_date), config, t, status)
                results.append({"ticker": ticker, "signal": signal,
                                "final_state": final_state, "saved_path": str(saved_path or ""),
                                "cost": pos.get("cost"), "shares": pos.get("shares"),
                                "error": None})
                status.write(t["ticker_done"].format(ticker=ticker, signal=signal or "N/A"))
            except Exception as exc:  # noqa: BLE001 — one failure shouldn't sink the batch
                results.append({"ticker": ticker, "error": str(exc),
                                "cost": pos.get("cost"), "shares": pos.get("shares")})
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
        st.write("")
        _render_ready_card(t)


if __name__ == "__main__":
    main()
