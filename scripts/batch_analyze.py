"""One-off analysis over ticker(s) passed on the command line (Chinese, fast mode).

Usage: python scripts/batch_analyze.py 002129.SZ [600522.SS ...]

Fast mode (1 debate + 1 risk round) keeps each ticker inside the background
run-time budget; run one ticker per invocation for reliability.
"""
import os
import sys

from tradingagents.default_config import DEFAULT_CONFIG
from tradingagents.graph.trading_graph import TradingAgentsGraph

TICKERS = sys.argv[1:] or ["002129.SZ", "600522.SS", "002031.SZ"]
DATE = os.environ.get("TA_DATE", "2026-07-08")
ROUNDS = int(os.environ.get("TA_ROUNDS", "5"))  # debate + risk rounds

cfg = DEFAULT_CONFIG.copy()
cfg["output_language"] = "简体中文"
cfg["max_debate_rounds"] = ROUNDS
cfg["max_risk_discuss_rounds"] = ROUNDS

for i, tk in enumerate(TICKERS, 1):
    print(f"\n===START=== {tk} ({i}/{len(TICKERS)})", flush=True)
    try:
        ta = TradingAgentsGraph(debug=False, config=cfg.copy())
        _, decision = ta.propagate(tk, DATE)
        print(f"===RESULT=== {tk} | {decision}", flush=True)
    except Exception as exc:  # noqa: BLE001
        print(f"===ERROR=== {tk} | {type(exc).__name__}: {exc}", flush=True)
print("\n===BATCH DONE===", flush=True)
