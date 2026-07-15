"""Ticker validation against Yahoo, with auto-suffixing for bare A-share codes.

Ported from the Streamlit UI so both front-ends share identical behavior.
"""

from __future__ import annotations

import re


def _yahoo_check(s: str) -> dict | None:
    """Return {name} if Yahoo has a live price for ``s``, else None (ambiguous)."""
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


def resolve_ticker(sym: str) -> dict:
    """Validate a ticker, auto-fixing bare 6-digit A-share codes.

    Returns {input, ok, resolved, name, note} where note ∈
    {"", "fixed", "unverified", "missing"}.
    """
    sym = (sym or "").strip().upper()
    hit = _yahoo_check(sym)
    if hit:
        return {"input": sym, "ok": True, "resolved": sym, "name": hit["name"], "note": ""}

    if re.fullmatch(r"\d{6}", sym):
        order = [".SS", ".SZ"] if sym[0] in "69" else [".SZ", ".SS"]
        for suf in order:
            hit = _yahoo_check(sym + suf)
            if hit:
                return {"input": sym, "ok": True, "resolved": sym + suf, "name": hit["name"], "note": "fixed"}

    # Fail-open on network trouble: if a known-good canary also fails, let it through.
    if _yahoo_check("AAPL") is None:
        return {"input": sym, "ok": True, "resolved": sym, "name": "", "note": "unverified"}

    return {"input": sym, "ok": False, "resolved": None, "name": "", "note": "missing"}


def resolve_all(tickers: list[str]) -> list[dict]:
    return [resolve_ticker(s) for s in tickers]
