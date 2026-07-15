"""FastAPI app: config, ticker validation, live price, and the streaming run.

Run (dev):
    uvicorn web.backend.main:app --reload --port 8000

The React dev server (Vite, :5173) proxies /api here. In production, build the
frontend and it is served as static files from ``web/frontend/dist``.
"""

from __future__ import annotations

import base64
import os
import secrets
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles

# Importing the package triggers .env loading (provider keys, TRADINGAGENTS_* overrides).
import tradingagents  # noqa: F401
from tradingagents.default_config import DEFAULT_CONFIG

from .analyze import (
    cancel_run,
    get_run,
    load_disk_results,
    load_run_result,
    recent_history,
    start_consensus,
    start_run,
)
from .mcp_server import mcp as _mcp
from .plan import live_price
from .resolve import resolve_all
from .schemas import AnalyzeRequest, ByRunRequest, ValidateRequest

# Dropdown universe for the portfolio table — typical, liquid US names.
US_STOCKS = [
    "NVDA", "AAPL", "MSFT", "GOOGL", "AMZN", "META", "TSLA", "AMD", "INTC", "AVGO",
    "MU", "QCOM", "TSM", "ORCL", "CRM", "ADBE", "NFLX", "SMCI", "PLTR", "COIN",
    "MRVL", "ARM", "DELL", "JPM", "BAC", "GS", "V", "MA", "DIS", "BA",
    "WMT", "COST", "HD", "KO", "PEP", "MCD", "NKE", "SBUX", "XOM", "CVX",
    "PFE", "JNJ", "LLY", "UNH", "MRK", "T", "VZ", "F", "GM", "UBER",
    "DRAM", "SPY", "QQQ", "IWM", "SMH", "ARKK",
]

# Common China A-share suggestions (code + name) for the ticker autocomplete.
A_STOCKS = [
    {"code": "601231.SS", "name": "环旭电子"},
    {"code": "600519.SS", "name": "贵州茅台"},
    {"code": "600522.SS", "name": "中天科技"},
    {"code": "601318.SS", "name": "中国平安"},
    {"code": "600036.SS", "name": "招商银行"},
    {"code": "601899.SS", "name": "紫金矿业"},
    {"code": "600900.SS", "name": "长江电力"},
    {"code": "600030.SS", "name": "中信证券"},
    {"code": "000001.SZ", "name": "平安银行"},
    {"code": "000858.SZ", "name": "五粮液"},
    {"code": "002594.SZ", "name": "比亚迪"},
    {"code": "300750.SZ", "name": "宁德时代"},
    {"code": "002415.SZ", "name": "海康威视"},
    {"code": "000333.SZ", "name": "美的集团"},
    {"code": "002129.SZ", "name": "TCL中环"},
    {"code": "002031.SZ", "name": "巨轮智能"},
]

_mcp_app = _mcp.streamable_http_app()


@asynccontextmanager
async def _lifespan(_app: FastAPI):
    # Run the MCP streamable-HTTP session manager for the mounted /mcp endpoint.
    async with _mcp.session_manager.run():
        yield


app = FastAPI(title="Insight Console API", lifespan=_lifespan)


class BasicAuthMiddleware:
    """Gate every request behind HTTP Basic Auth when INSIGHT_PASS is set.

    Pure ASGI (not BaseHTTPMiddleware) so it never buffers streaming responses
    — important for the /mcp/ streamable endpoint. /api/health and CORS
    preflight (OPTIONS) stay open.
    """

    def __init__(self, app, user: str, password: str):
        self.app = app
        self.user = user
        self.password = password

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or not self.password:
            return await self.app(scope, receive, send)
        if scope.get("method") == "OPTIONS" or scope.get("path") == "/api/health":
            return await self.app(scope, receive, send)
        headers = dict(scope.get("headers") or [])
        auth = headers.get(b"authorization", b"").decode()
        if self._ok(auth):
            return await self.app(scope, receive, send)
        resp = Response(status_code=401, headers={"WWW-Authenticate": 'Basic realm="Insight Console"'})
        return await resp(scope, receive, send)

    def _ok(self, auth: str) -> bool:
        if not auth.startswith("Basic "):
            return False
        try:
            user, _, pw = base64.b64decode(auth[6:]).decode().partition(":")
        except Exception:  # noqa: BLE001
            return False
        return secrets.compare_digest(user, self.user) and secrets.compare_digest(pw, self.password)


# Password gate (active only when INSIGHT_PASS is set in the environment/.env).
app.add_middleware(
    BasicAuthMiddleware,
    user=os.getenv("INSIGHT_USER", "admin"),
    password=os.getenv("INSIGHT_PASS", ""),
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# MCP endpoint for NVCortex / Claude CLI (registered as an http MCP server).
app.mount("/mcp", _mcp_app)


@app.get("/api/health")
def health() -> dict:
    return {"ok": True}


@app.get("/api/config")
def config() -> dict:
    """Defaults for the sidebar (provider/models from .env) + the ticker universe."""
    return {
        "provider": str(DEFAULT_CONFIG["llm_provider"]),
        "deep_model": str(DEFAULT_CONFIG["deep_think_llm"]),
        "quick_model": str(DEFAULT_CONFIG["quick_think_llm"]),
        "backend_url": str(DEFAULT_CONFIG.get("backend_url") or ""),
        "max_debate_rounds": int(DEFAULT_CONFIG["max_debate_rounds"]),
        "max_risk_discuss_rounds": int(DEFAULT_CONFIG["max_risk_discuss_rounds"]),
        "us_stocks": US_STOCKS,
        "a_stocks": A_STOCKS,
    }


@app.post("/api/validate")
def validate(req: ValidateRequest) -> dict:
    return {"resolutions": resolve_all([t for t in req.tickers if t.strip()])}


@app.get("/api/price")
def price(ticker: str) -> dict:
    return {"ticker": ticker, "price": live_price(ticker)}


@app.post("/api/analyze")
def analyze(req: AnalyzeRequest) -> dict:
    """Start an analysis job; returns its run id. Poll /api/runs/{id} for progress."""
    return {"run_id": start_run(req)}


@app.post("/api/consensus")
def consensus(req: AnalyzeRequest, n: int = 5) -> dict:
    """Start a consensus run: N independent analysis draws for the FIRST ticker,
    aggregated into a vote split + median target/stop + a position-aware order
    ladder. Poll /api/runs/{id}; when done the state carries a `consensus` object.
    Tames single-run signal noise."""
    p = next((p for p in req.positions if (p.ticker or "").strip()), None)
    if p is None:
        raise HTTPException(status_code=400, detail="no ticker provided")
    return {"run_id": start_consensus(p.ticker, req.date, n, req,
                                      cost=p.cost, shares=p.shares, budget=p.budget, price=p.price)}


@app.get("/api/runs/{rid}")
def run_status(rid: str) -> dict:
    st = get_run(rid)
    if st is None:
        raise HTTPException(status_code=404, detail="unknown run id")
    return st


@app.post("/api/runs/{rid}/cancel")
def run_cancel(rid: str) -> dict:
    return {"ok": cancel_run(rid)}


@app.post("/api/results/latest")
def results_latest(req: AnalyzeRequest) -> dict:
    """Return the latest saved reports for the given holdings/date (no re-run)."""
    return {"results": load_disk_results(req)}


@app.get("/api/history")
def history(limit: int = 3) -> dict:
    """Most recent saved analyses (any ticker), newest first, with dates."""
    return {"history": recent_history(limit)}


@app.post("/api/results/by-run")
def results_by_run(req: ByRunRequest) -> dict:
    """Load one specific saved run by its directory name (distinguishes same-day runs)."""
    return {"result": load_run_result(req.run, req.cost, req.shares, req.budget)}


# In production, serve the built SPA (if present) at the root. index.html is
# served no-cache so the browser always picks up the latest hashed asset bundle
# after a rebuild (the assets themselves are content-hashed → safe to cache).
_DIST = Path(__file__).resolve().parents[1] / "frontend" / "dist"
if _DIST.is_dir():

    @app.get("/", include_in_schema=False)
    def _index() -> FileResponse:
        return FileResponse(_DIST / "index.html", headers={"Cache-Control": "no-cache"})

    app.mount("/", StaticFiles(directory=str(_DIST), html=True), name="spa")
