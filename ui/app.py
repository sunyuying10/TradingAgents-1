"""Streamlit UI for TradingAgents.

A thin front-end over ``TradingAgentsGraph``: it takes a ticker / date /
model configuration, streams the LangGraph run, and renders each agent's
markdown report live as the nodes complete — mirroring the streaming loop
in ``TradingAgentsGraph._run_graph`` so the UI shows progress instead of a
single blocking spinner.

Run it with:

    streamlit run ui/app.py

Configuration (LLM provider, models, backend URL, API keys) is read from
your ``.env`` exactly like the CLI — the sidebar just lets you override the
ticker, date, and a few knobs per run.

The language switcher drives both the UI chrome (via the ``TR`` table) and
the report output language (via the framework's ``output_language`` config),
so the interface is never a mix of English and Chinese.
"""

from __future__ import annotations

import datetime as _dt

import streamlit as st

# Importing the package triggers .env loading (see tradingagents/__init__.py),
# so provider keys / TRADINGAGENTS_* overrides are picked up before we read
# DEFAULT_CONFIG below.
import tradingagents  # noqa: F401
from tradingagents.default_config import DEFAULT_CONFIG
from tradingagents.graph.trading_graph import TradingAgentsGraph

# Report state-keys, in pipeline order, with the emoji used in each tab label.
# The human-readable label + agent name are localized via the TR table below.
STAGE_ORDER: list[tuple[str, str]] = [
    ("market_report", "📈"),
    ("sentiment_report", "💬"),
    ("news_report", "📰"),
    ("fundamentals_report", "📊"),
    ("investment_plan", "🧭"),
    ("trader_investment_plan", "💼"),
    ("final_trade_decision", "🎯"),
]

# Trader/PM action → (emoji, Streamlit color) for the decision banner.
_ACTION_STYLE = {
    "BUY": ("🟢", "normal"),
    "OVERWEIGHT": ("🟢", "normal"),
    "HOLD": ("🟡", "off"),
    "SELL": ("🔴", "inverse"),
    "UNDERWEIGHT": ("🔴", "inverse"),
}

# UI string table. Every user-visible label lives here keyed by language so the
# switcher can re-render the whole interface consistently. ``output_language``
# is the value handed to the framework config for report generation.
TR = {
    "English": {
        "output_language": "English",
        "caption": "Multi-agent LLM trading analysis. Configuration (provider, "
                   "models, API keys) comes from your `.env`; override per-run below.",
        "run_settings": "Run settings",
        "ticker": "Ticker",
        "ticker_help": "e.g. NVDA, 0700.HK, BTC-USD. Chinese A-shares need an "
                       "exchange suffix: Shanghai .SS / Shenzhen .SZ.",
        "ticker_hint": "💡 A-shares need a suffix: Shanghai `.SS` / Shenzhen `.SZ` "
                       "(e.g. `600522.SS`)",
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
        "debate_rounds": "Debate rounds",
        "risk_rounds": "Risk-discussion rounds",
        "run": "▶️ Run analysis",
        "need_ticker": "Please enter a ticker.",
        "analyzing": "Analyzing **{ticker}** as of **{date}** via `{provider}` / "
                     "`{model}` — this can take several minutes.",
        "no_refresh": "⏳ Keep this tab open and **do not refresh** while the run is "
                      "in progress — refreshing restarts the session and cancels it. "
                      "Completed reports are also saved to disk (path shown below).",
        "failed": "Analysis failed: {err}",
        "save_failed": "Analysis succeeded but saving reports/memory failed: {err}",
        "saved_to": "📁 Reports saved to `{path}`",
        "prompt_start": "Set a ticker and date in the sidebar, then click **Run analysis**.",
        "status_running": "Analysis running…",
        "status_complete": "Analysis complete",
        "waiting_for": "Waiting for {agent}…",
        "ready": "✅ **{agent}** — {label} ready",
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
        "ticker": "证券代码",
        "ticker_help": "例如 NVDA、0700.HK、BTC-USD。A 股需带交易所后缀:"
                       "上海 .SS / 深圳 .SZ。",
        "ticker_hint": "💡 A 股需带后缀:上海 `.SS` / 深圳 `.SZ`(如 `600522.SS`)",
        "date": "分析日期",
        "language": "Language / 语言",
        "language_help": "界面和分析报告的语言。内部智能体辩论保持英文以保证推理质量。",
        "model_header": "模型(默认来自 .env)",
        "provider": "LLM 提供方",
        "deep_model": "深度思考模型",
        "quick_model": "快速思考模型",
        "backend_url": "后端地址",
        "depth_header": "分析深度",
        "debate_rounds": "多空辩论轮数",
        "risk_rounds": "风险辩论轮数",
        "run": "▶️ 开始分析",
        "need_ticker": "请输入证券代码。",
        "analyzing": "正在分析 **{ticker}**(日期 **{date}**),使用 `{provider}` / "
                     "`{model}` —— 可能需要几分钟。",
        "no_refresh": "⏳ 运行期间请保持本页打开、**不要刷新** —— 刷新会重启会话并中断"
                      "本次运行。完成的报告也会保存到磁盘(路径见下方)。",
        "failed": "分析失败:{err}",
        "save_failed": "分析成功,但保存报告/记忆失败:{err}",
        "saved_to": "📁 报告已保存至 `{path}`",
        "prompt_start": "在左侧填入证券代码和日期,然后点击 **开始分析**。",
        "status_running": "分析进行中…",
        "status_complete": "分析完成",
        "waiting_for": "等待{agent}…",
        "ready": "✅ **{agent}** —— {label} 已就绪",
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


def _build_config(overrides: dict) -> dict:
    config = DEFAULT_CONFIG.copy()
    config.update(overrides)
    return config


def run_analysis(ticker: str, trade_date: str, config: dict, t: dict) -> tuple[dict, str, object]:
    """Stream the graph, updating the UI live, and return (final_state, signal, saved_path)."""
    ta = TradingAgentsGraph(debug=False, config=config)
    asset_type = _detect_asset_type(ticker)

    # Best-effort reflection on prior runs for this ticker (same as propagate()).
    # Never let a memory-log hiccup block the analysis.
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

    status = st.status(t["status_running"], expanded=True)
    done: set[str] = set()

    # One tab per report stage, each with a placeholder we fill in as chunks arrive.
    tab_labels = [f"{emoji} {t['stages'][key][0]}" for key, emoji in STAGE_ORDER]
    tabs = st.tabs(tab_labels)
    placeholders = {}
    for (key, _emoji), tab in zip(STAGE_ORDER, tabs, strict=True):
        agent = t["stages"][key][1]
        with tab:
            placeholders[key] = st.empty()
            placeholders[key].info(t["waiting_for"].format(agent=agent))

    final_state: dict = {}
    for chunk in ta.graph.stream(init_state, **args):
        final_state.update(chunk)
        for key, _emoji in STAGE_ORDER:
            if key in done or not _has(final_state, key):
                continue
            done.add(key)
            label, agent = t["stages"][key]
            status.write(t["ready"].format(agent=agent, label=label))
            placeholders[key].markdown(str(final_state[key]))

    status.update(label=t["status_complete"], state="complete")

    signal = ta.process_signal(final_state.get("final_trade_decision", ""))

    # Match propagate()'s side effects so memory log + saved reports stay in sync.
    # The saved report path is surfaced in the UI so a completed run is never
    # lost even if the browser is refreshed (which restarts the Streamlit session).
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

    # Surface the bull/bear and risk debates for the curious.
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


def main() -> None:
    st.set_page_config(page_title="TradingAgents", page_icon="📈", layout="wide")

    # Language first, so every label below renders in the chosen language.
    lang = st.sidebar.radio(
        TR["English"]["language"],
        options=list(TR.keys()),
        horizontal=True,
        help=TR["English"]["language_help"],
    )
    t = TR[lang]

    st.title("📈 TradingAgents")
    st.caption(t["caption"])

    with st.sidebar:
        st.header(t["run_settings"])
        ticker = st.text_input(t["ticker"], value="NVDA", help=t["ticker_help"]).strip()
        st.caption(t["ticker_hint"])
        trade_date = st.date_input(t["date"], value=_dt.date.today())

        st.divider()
        st.subheader(t["model_header"])
        provider = st.text_input(t["provider"], value=str(DEFAULT_CONFIG["llm_provider"]))
        deep_model = st.text_input(t["deep_model"], value=str(DEFAULT_CONFIG["deep_think_llm"]))
        quick_model = st.text_input(t["quick_model"], value=str(DEFAULT_CONFIG["quick_think_llm"]))
        backend_url = st.text_input(t["backend_url"], value=str(DEFAULT_CONFIG.get("backend_url") or ""))

        st.divider()
        st.subheader(t["depth_header"])
        debate_rounds = st.slider(t["debate_rounds"], 1, 5, int(DEFAULT_CONFIG["max_debate_rounds"]))
        risk_rounds = st.slider(t["risk_rounds"], 1, 5, int(DEFAULT_CONFIG["max_risk_discuss_rounds"]))

        run = st.button(t["run"], type="primary", use_container_width=True)

    if run:
        if not ticker:
            st.error(t["need_ticker"])
            st.stop()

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

        st.info(t["analyzing"].format(ticker=ticker, date=trade_date, provider=provider, model=deep_model))
        st.warning(t["no_refresh"])
        try:
            final_state, signal, saved_path = run_analysis(ticker, str(trade_date), config, t)
        except Exception as exc:  # noqa: BLE001
            st.error(t["failed"].format(err=exc))
            st.exception(exc)
            st.stop()

        st.session_state["last_result"] = (signal, final_state, str(saved_path or ""))

    if "last_result" in st.session_state:
        signal, final_state, saved_path = st.session_state["last_result"]
        st.divider()
        _render_decision(signal, final_state, t)
        if saved_path:
            st.caption(t["saved_to"].format(path=saved_path))
    else:
        st.info(t["prompt_start"])


if __name__ == "__main__":
    main()
