"""MCP server exposing TradingAgents as tools (for NVCortex / Claude CLI).

Mounted on the FastAPI backend at /mcp (see main.py). Reuses the same job
registry and disk-loading helpers as the web UI, so an analysis started from
Slack shows up in the web UI and vice-versa. Output is condensed for chat.
"""

from __future__ import annotations

import datetime as _dt

from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings

from . import analyze as az
from .plan import live_price
from .schemas import AnalyzeRequest, Position

# streamable_http_path="/" so mounting the app at "/mcp" yields the endpoint at
# /mcp (not /mcp/mcp). DNS-rebinding protection is disabled so the endpoint is
# reachable by IP/hostname (e.g. a remote host on the LAN), not just localhost —
# this is a single-user internal tool behind the network perimeter.
mcp = FastMCP(
    "insight-console",
    streamable_http_path="/",
    transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
)


def _today() -> str:
    return _dt.date.today().isoformat()


def _fmt_plan(res: dict) -> str:
    """One compact block per ticker: signal, price/PnL, target/stop, orders."""
    if res.get("error"):
        return f"{res['ticker']}: ❌ {res['error']}"
    p = res.get("plan") or {}
    lines = [f"*{res['ticker']}* — {res.get('signal') or 'N/A'}"]
    if p.get("price") is not None:
        seg = f"现价 ${p['price']}"
        if p.get("cost"):
            seg += f" · 成本 ${p['cost']}"
        if p.get("pnl"):
            pct = p["pnl"]["pct"]
            seg += f" · {'+' if pct >= 0 else ''}{pct}%"
        lines.append(seg)
    tgt = []
    if p.get("target") is not None:
        tgt.append(f"目标 ${p['target']}")
    if p.get("stop") is not None:
        tgt.append(f"止损 ${p['stop']}")
    if tgt:
        lines.append(" · ".join(tgt))
    orders = p.get("orders") or []
    if orders:
        no_pos = not (p.get("shares") and p["shares"] > 0)
        if any(o["type"] == "sell_all" for o in orders):
            verb = "清仓(若了结)"
        elif no_pos and p.get("action") == "bullish":
            verb = "建仓"
        else:
            verb = {"bullish": "加仓", "bearish": "减仓"}.get(p.get("action"), "动作")
        parts = []
        for o in orders:
            mark = ">" if o["type"] in ("buy_breakout", "sell_break") else ""
            qty = o["shares"] if o.get("shares") is not None else "按预算"
            parts.append(f"{mark}${o['price']}×{qty}")
        lines.append(f"{verb}: " + "  ".join(parts))
    else:
        lines.append("持有观察")
    for n in p.get("notes") or []:
        if n["type"] == "entry":
            seg = f"共约 {n['shares']} 股 ≈ ${n['invested']:,.0f},均价 ${n['avg']}"
            if n.get("upside") is not None:
                seg += f",到目标 {'+' if n['upside'] >= 0 else ''}{n['upside']}%"
            lines.append(seg)
        elif n["type"] == "budget_small":
            lines.append("预算不足一手,请提高预算或按上方价位自定股数。")
        elif n["type"] == "no_long":
            lines.append("回避,不建议做多。")
        elif n["type"] == "hold":
            lines.append("持有观察,到目标或止损再动。")
        elif n["type"] in ("sell_all_binary", "single_lot_binary"):
            lines.append("这是你的全部持仓,减仓量取整后=全部 → 「持有 或 清仓(全卖)」二元决策。"
                         "温和 Underweight 下继续持有也合理,想彻底了结才清仓。")
    return "\n".join(lines)


@mcp.tool()
def analyze(ticker: str, cost: float | None = None, shares: float | None = None,
            budget: float | None = None, date: str | None = None) -> str:
    """Start a TradingAgents analysis for ONE ticker (US or A-share code like 601231.SS).

    cost/shares are the user's holding (optional; leave blank if they don't hold it).
    budget: cash they'd deploy for a NEW position — pass it (with shares blank) when
    the user asks "should I open a position / how many shares for $X". date defaults
    to today (YYYY-MM-DD). The run takes ~5-10 minutes and executes asynchronously —
    this returns a run_id immediately. Poll analysis_status(run_id) for the plan, or
    use latest_analysis for a previously-saved result.
    """
    req = AnalyzeRequest(positions=[Position(ticker=ticker, cost=cost, shares=shares, budget=budget)],
                         date=date or _today())
    rid = az.start_run(req)
    return (f"已启动 {ticker} 的分析(run_id: `{rid}`),约 5-10 分钟。\n"
            f"稍后用 analysis_status('{rid}') 查看进度和结论。")


@mcp.tool()
def analyze_portfolio(positions: list[dict], date: str | None = None) -> str:
    """Start a parallel analysis for MULTIPLE holdings.

    positions: a list of {"ticker": str, "cost": number|null, "shares": number|null}.
    Runs all tickers concurrently (~time of the slowest single one). Returns a
    run_id; poll analysis_status(run_id).
    """
    reqs = [Position(ticker=p.get("ticker", ""), cost=p.get("cost"), shares=p.get("shares"))
            for p in positions if p.get("ticker")]
    if not reqs:
        return "没有有效的持仓代码。"
    rid = az.start_run(AnalyzeRequest(positions=reqs, date=date or _today()))
    return (f"已并行启动 {len(reqs)} 只标的的分析(run_id: `{rid}`)。\n"
            f"用 analysis_status('{rid}') 查看进度;哪只先完成先出结论。")


def _fmt_consensus(c: dict) -> str:
    """Vote split + median/range bands for a consensus run."""
    if not c or not c.get("n"):
        return "共识无有效结果(所有抽样都失败了)。"
    total = c["n"]
    lines = [f"*{c['ticker']}* — {total} 次共识"]
    if c.get("price") is not None:
        lines.append(f"现价 ${c['price']}")
    vs = sorted(c.get("votes", {}).items(), key=lambda kv: -kv[1])
    lines.append("投票:" + " · ".join(f"{k} {v}/{total}" for k, v in vs))
    lines.append(f"主流:*{c.get('modal_signal')}*（{int(c.get('agreement', 0) * 100)}% 一致）")
    tg, st_ = c.get("target"), c.get("stop")
    if tg:
        lines.append(f"目标中位 ${tg['median']}（{tg['lo']}–{tg['hi']}）")
    if st_:
        lines.append(f"止损中位 ${st_['median']}（{st_['lo']}–{st_['hi']}）")
    if c.get("agreement", 0) < 0.6:
        lines.append("⚠️ 分歧较大,信号不稳,建议以中位区间和逻辑为准而非单一评级。")
    # Concrete order ladder from the consensus (modal signal + median target/stop).
    plan = c.get("plan")
    if plan and plan.get("orders"):
        res = {"ticker": c["ticker"], "signal": c.get("modal_signal"), "plan": plan}
        body = _fmt_plan(res).split("\n")
        # Drop the first line (ticker/signal header, already shown above).
        lines.append("— 挂单方案 —")
        lines.extend(body[1:])
    return "\n".join(lines)


@mcp.tool()
def analyze_consensus(ticker: str, n: int = 5, cost: float | None = None,
                      shares: float | None = None, budget: float | None = None,
                      date: str | None = None) -> str:
    """Run the analysis N times (default 5, max 9) for ONE ticker and report the
    CONSENSUS — vote split + median target/stop + a position-aware order ladder —
    instead of one noisy draw.

    A single run is one stochastic sample; the signal can flip Overweight↔Hold
    between runs at the same price. Use this when the user wants a stable read or
    distrusts a single result. Pass cost/shares (their holding) so the consensus
    also returns concrete order prices. Draws run in parallel, so wall-clock ≈ one
    run (~5-10 min). Returns a run_id; poll analysis_status(run_id).
    """
    d = date or _today()
    rid = az.start_consensus(
        AnalyzeRequest(
            positions=[Position(ticker=ticker, cost=cost, shares=shares, budget=budget)],
            date=d),
        int(n))
    return (f"已启动 {ticker} 的 *{n} 次共识分析*(run_id: `{rid}`),约 5-10 分钟。\n"
            f"用 analysis_status('{rid}') 看投票分布 + 挂单方案。")


@mcp.tool()
def analysis_status(run_id: str) -> str:
    """Check a running analysis: per-ticker progress + any finished plans (or, for a
    consensus run, the vote split once done)."""
    st = az.get_run(run_id)
    if st is None:
        return f"未找到 run_id `{run_id}`(可能进程已重启)。可用 latest_analysis 读已存报告。"
    if st.get("kind") == "consensus":
        prog = st["progress"]
        tks = prog.get("tickers", {})
        n_each = prog.get("n", 0)
        if not st["done"]:
            parts = [f"{tk} {v.get('done', 0)}/{v.get('n', n_each)}" for tk, v in tks.items()]
            return "共识进行中(每只 " + str(n_each) + " 次):" + " · ".join(parts) + " …"
        if st.get("error"):
            return f"共识失败:{st['error']}"
        cons = st.get("consensus") or []
        if not cons:
            return "共识无有效结果(所有抽样都失败了)。"
        return "\n\n".join(_fmt_consensus(c) for c in cons)
    prog = st["progress"]
    tks = prog["tickers"]
    done = sum(1 for v in tks.values() if v["status"] in ("done", "error"))
    lines = [f"进度:{done}/{prog['n']} 完成"]
    for tk, v in tks.items():
        lines.append(f"  {tk}: {len(v['stages'])}/7 ({v['status']})")
    if st.get("invalid"):
        lines.append("⚠️ 有代码在 Yahoo 上未找到,请检查后缀(A股 .SS/.SZ)。")
    if st["results"]:
        lines.append("\n— 已完成结论 —")
        lines.extend(_fmt_plan(r) for r in st["results"])
    if st["done"]:
        lines.append("\n✅ 全部完成。")
    return "\n".join(lines)


@mcp.tool()
def latest_analysis(ticker: str, cost: float | None = None, shares: float | None = None,
                    budget: float | None = None, date: str | None = None) -> str:
    """Load the latest SAVED analysis for a ticker (instant, no re-run).

    Rebuilds the actionable plan from the most recent report on `date` (default
    today), sized to the given cost/shares. For a "should I open a position"
    question, leave shares blank and pass budget (cash to deploy) — if the stock
    is rated bullish you'll get concrete entry share counts. Use this for a quick
    answer instead of waiting for a fresh analyze() run.
    """
    req = AnalyzeRequest(positions=[Position(ticker=ticker, cost=cost, shares=shares, budget=budget)],
                         date=date or _today())
    res = az.load_disk_results(req)
    return "\n\n".join(_fmt_plan(r) for r in res) if res else "该日期无已存报告。"


@mcp.tool()
def recent_analyses(limit: int = 5) -> str:
    """List the most recent saved analyses (any ticker) with their dates + ratings."""
    h = az.recent_history(limit)
    if not h:
        return "暂无历史分析。"
    return "\n".join(f"{x['date']} {x['time']} · {x['ticker']} · {x['signal']}" for x in h)


@mcp.tool()
def price(ticker: str) -> str:
    """Live price for a ticker (US or A-share like 601231.SS)."""
    p = live_price(ticker)
    return f"{ticker}: ${p}" if p is not None else f"{ticker}: 价格获取失败(检查代码)。"
