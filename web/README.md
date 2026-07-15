# TradingAgents Web

A React + FastAPI front-end for TradingAgents, replacing the Streamlit UI.

- **Backend** (`web/backend/`, FastAPI): wraps `TradingAgentsGraph`, streams
  per-agent progress over SSE, computes the position-aware action plan, validates
  tickers, and serves live prices.
- **Frontend** (`web/frontend/`, React + Vite + TypeScript + Tailwind v4):
  portfolio table (cost/shares → live total), streaming run progress, per-ticker
  report tabs, and the concrete buy/sell action plan. Bilingual (中/EN) + dark mode.

## Run

### Production-style (one port, recommended)
```bash
cd web/frontend && npm install && npm run build      # build the SPA once
cd ../.. && ./.venv/bin/python -m uvicorn web.backend.main:app --port 8000
# open http://localhost:8000  (uvicorn serves both the API and the built SPA)
```

### Dev (hot reload, two ports)
```bash
cd web/frontend && npm install    # first time only
./web/dev.sh                      # FastAPI :8000 + Vite :5173
# open http://localhost:5173
```

## API
| Method | Path | Purpose |
|---|---|---|
| GET | `/api/config` | provider/model defaults + ticker universe |
| POST | `/api/validate` | validate/auto-suffix tickers |
| GET | `/api/price?ticker=` | live price (Yahoo, 5-min cache) |
| POST | `/api/analyze` | **SSE** stream: `ticker_start` → `stage`×7 → `ticker_done` → `done` |

Config (LLM provider, models, API keys) is read from the repo `.env`, same as the CLI.

## MCP endpoint (for NVCortex / Claude CLI)

The backend also exposes an **MCP server** at `http://127.0.0.1:8000/mcp/` (note the
trailing slash — the SPA catch-all swallows the bare `/mcp`). Tools: `analyze`,
`analyze_portfolio`, `analysis_status`, `latest_analysis`, `recent_analyses`,
`price` — they reuse the same job registry and disk store as the web UI.

Register it in an MCP client (e.g. `~/.claude.json` or NVCortex's
`~/.nvcortex/config/mcp_config.json`):
```json
{ "name": "trading-agents", "type": "http", "url": "http://127.0.0.1:8000/mcp/", "timeout": 120 }
```
If the client's environment sets an HTTP proxy (e.g. Privoxy), add
`NO_PROXY=127.0.0.1,localhost` so it reaches the local backend directly.

## Housekeeping
Old run artifacts under `~/.tradingagents/logs` are pruned to the last 7 days
daily by `scripts/cleanup_reports.py` (launchd job `com.tradingagents.cleanup`).
