"""Position-aware action plan — the concrete, executable conclusion.

Turns a signal (Overweight/Buy/Sell/…) plus the user's cost & shares into a
laddered set of orders (buy limits, breakout add, or trim tranches), the live
price, unrealized P/L, and the target/stop parsed from the analysis text.

Output is STRUCTURED (no display strings): order/note ``type`` codes and raw
numbers. The frontend maps types to localized labels and formats numbers, so
this module is language-neutral.
"""

from __future__ import annotations

import re
import time

# --- live price with a tiny in-process TTL cache (Yahoo) -------------------
_PRICE_CACHE: dict[str, tuple[float, float | None]] = {}
_PRICE_TTL = 300.0  # seconds


def live_price(ticker: str) -> float | None:
    """Latest price from Yahoo, cached for 5 min. None on any failure."""
    now = time.time()
    hit = _PRICE_CACHE.get(ticker)
    if hit and now - hit[0] < _PRICE_TTL:
        return hit[1]
    price: float | None = None
    try:
        import yfinance as yf

        v = getattr(yf.Ticker(ticker).fast_info, "last_price", None)
        price = round(float(v), 2) if v and float(v) > 0 else None
    except Exception:  # noqa: BLE001 — price is best-effort
        price = None
    _PRICE_CACHE[ticker] = (now, price)
    return price


# A currency-tagged number: $350, ¥12.5, US$400, $1,234.5 (comma groups ok).
_MONEY_RE = re.compile(r"(?:US)?\s*[$¥]\s*(-?[0-9][0-9,]*(?:\.[0-9]+)?)")
# A bare number (fallback only).
_BARE_RE = re.compile(r"[^0-9\-]{0,12}(-?[0-9]+(?:\.[0-9]+)?)")


def _num_after(text: str, keywords: list[str]) -> float | None:
    """First *price-like* number following any of ``keywords`` in ``text``.

    Prefers a currency-tagged number ($/¥/US$) within a short window after the
    keyword, so list markers ("2."), horizons ("12 个月"), and phase numbers
    ("第 2 阶段") aren't mistaken for a price — the failure mode a bare
    "first number after the label" regex hit on newer models' markdown output.
    Falls back to a bare number only when no tagged one sits near any keyword.
    """
    best_bare: float | None = None
    for kw in keywords:
        for m in re.finditer(re.escape(kw), text, re.I):
            window = text[m.end(): m.end() + 40]
            cm = _MONEY_RE.search(window)
            if cm:
                try:
                    return float(cm.group(1).replace(",", ""))
                except ValueError:
                    pass
            if best_bare is None:
                bm = _BARE_RE.match(window)
                if bm:
                    try:
                        best_bare = float(bm.group(1))
                    except ValueError:
                        pass
    return best_bare


def _lot_size(ticker: str) -> int:
    """Minimum tradable lot. China A-shares (.SS / .SZ) trade in 100-share lots;
    US and most others trade single shares."""
    return 100 if ticker.strip().upper().endswith((".SS", ".SZ")) else 1


def _round_lot(x: float, lot: int) -> int:
    """Round a raw share count to the nearest whole lot (0 allowed)."""
    return int(round(x / lot)) * lot


def _orders(action: str, price: float, cost, shares, target, stop, trim_pct: float,
            lot: int, budget: float | None = None):
    """Build (orders, notes) as structured dicts. See module docstring.

    ``lot`` quantizes share counts: 100 for A-shares (whole-lot buy/sell), 1 for
    US (single-share). Tranches that round to 0 lots are dropped; for A-shares a
    single-lot holding becomes a binary hold-or-clear decision.

    ``budget`` (optional): for a NO-position bullish entry, size the entry
    tranches by this cash amount (40% starter at market, 60% at the support
    limit), rounded to whole lots — turning "per budget" into concrete shares.
    """
    orders: list[dict] = []
    notes: list[dict] = []
    have = bool(shares and shares > 0)

    def buy(x: float) -> int:  # US: >=1 share; A-share: nearest whole lot
        return max(lot, _round_lot(x, lot)) if lot == 1 else _round_lot(x, lot)

    if action == "bullish":
        l1 = round(price * 0.985, 2)
        l2 = round(max(stop * 1.005, price * 0.95), 2) if (stop and 0 < stop < price) else round(price * 0.95, 2)
        if l2 >= l1:  # keep the ladder strictly descending
            l2 = round(l1 * 0.97, 2)
        brk = round(price * 1.03, 2)
        if have:
            if budget and budget > 0:
                # Size the ADD by cash (35% shallow / 40% support / 25% breakout),
                # rounded to lots — "I hold X and want to deploy $B more".
                a1 = _round_lot((budget * 0.35) / l1, lot)
                a2 = _round_lot((budget * 0.40) / l2, lot)
                ab = _round_lot((budget * 0.25) / brk, lot)
                if a1 <= 0 and a2 <= 0 and ab <= 0:
                    notes.append({"type": "budget_small"})
            else:
                a1, a2, ab = buy(shares * 0.6), buy(shares * 0.4), buy(shares * 0.3)
                if a1 <= 0 and a2 <= 0:  # A-share holding under half a lot — seed one lot
                    a1 = lot
            for px, qty, note in ((l1, a1, "shallow"), (l2, a2, "support"), (brk, ab, "confirm")):
                if qty > 0:
                    otype = "buy_breakout" if note == "confirm" else "buy_limit"
                    orders.append({"type": otype, "price": px, "shares": qty, "note": note})
            if cost and (a1 + a2) > 0:
                blended = (cost * shares + l1 * a1 + l2 * a2) / (shares + a1 + a2)
                note = {"type": "blended", "blended": round(blended, 2)}
                if target:
                    note["upside"] = round((target / blended - 1) * 100, 1)
                notes.append(note)
            notes.append({"type": "avoid"})
        elif budget and budget > 0:
            # Size a fresh entry by cash: 40% starter now, 60% at the support limit.
            s1 = _round_lot((budget * 0.4) / price, lot)
            s2 = _round_lot((budget * 0.6) / l2, lot)
            if s1 <= 0 and s2 <= 0:
                orders.append({"type": "buy_market", "price": price, "shares": None, "note": "starter"})
                orders.append({"type": "buy_limit", "price": l2, "shares": None, "note": "support"})
                notes.append({"type": "budget_small"})
            else:
                if s1 > 0:
                    orders.append({"type": "buy_market", "price": price, "shares": s1, "note": "starter"})
                if s2 > 0:
                    orders.append({"type": "buy_limit", "price": l2, "shares": s2, "note": "support"})
                tot = s1 + s2
                invested = round(s1 * price + s2 * l2, 2)
                avg = round(invested / tot, 2) if tot else None
                note = {"type": "entry", "shares": tot, "invested": invested, "avg": avg}
                if target and avg:
                    note["upside"] = round((target / avg - 1) * 100, 1)
                notes.append(note)
        else:
            orders.append({"type": "buy_market", "price": price, "shares": None, "note": "starter"})
            orders.append({"type": "buy_limit", "price": l2, "shares": None, "note": "support"})
            notes.append({"type": "no_pos"})
        if lot > 1:
            notes.append({"type": "a_lot"})
        return orders, notes

    if action == "bearish":
        if not have:
            notes.append({"type": "no_long"})
            return orders, notes
        sp = round(price * 1.01, 2)
        bp = round(stop, 2) if (stop and stop < price) else round(price * 0.97, 2)
        tnow = min(int(round(shares)),
                   max(lot, _round_lot(shares * trim_pct, lot)) if lot == 1 else _round_lot(shares * trim_pct, lot))
        keep = int(round(shares)) - tnow
        # If the trim rounds to the WHOLE position (tiny holding — US 1 share or
        # A-share 1 lot), it's a hold-or-clear binary, not a mechanical "sell all".
        # Still give a concrete clear price (sell into strength) for the "if you
        # decide to clear" path; the stop line covers the break-down exit.
        if keep <= 0:
            orders.append({"type": "sell_all", "price": sp, "shares": int(round(shares)), "note": "clear_strength"})
            notes.append({"type": "sell_all_binary"})
            if lot > 1:
                notes.append({"type": "a_lot"})
            return orders, notes
        orders.append({"type": "sell_now", "price": sp, "shares": tnow, "note": "strength"})
        orders.append({"type": "sell_break", "price": bp, "shares": keep, "note": "exit"})
        if cost:
            notes.append({"type": "realized", "value": round((sp - cost) * tnow, 2)})
        notes.append({"type": "keep", "shares": keep, "pct": int(keep / shares * 100)})
        if lot > 1:
            notes.append({"type": "a_lot"})
        return orders, notes

    notes.append({"type": "hold"})
    return orders, notes


def build_plan(signal: str, ticker: str, cost, shares, final_state: dict, budget=None,
               price=None, target=None, stop=None) -> dict:
    """Assemble the full structured action plan for one ticker.

    ``budget`` (optional): cash to deploy for a no-position bullish entry, so the
    plan returns concrete share counts instead of "per budget".
    ``price`` (optional): a manual current-price override (e.g. pasted from the
    broker's real-time quote). When given it is used verbatim; otherwise the
    delayed yfinance price is fetched.
    ``target``/``stop`` (optional): explicit levels that override the ones parsed
    from ``final_state`` text — used by consensus mode to feed the MEDIAN target/
    stop across N draws instead of one draw's numbers.
    """
    action_raw = (signal or "").strip().upper()
    if action_raw in ("BUY", "OVERWEIGHT"):
        action = "bullish"
    elif action_raw in ("SELL", "UNDERWEIGHT"):
        action = "bearish"
    else:
        action = "neutral"

    text = "\n".join(str(final_state.get(k, "")) for k in
                     ("final_trade_decision", "trader_investment_plan", "investment_plan"))
    if target is None:
        target = _num_after(text, ["Price Target", "目标价格", "目标价"])
    if stop is None:
        stop = _num_after(text, ["Stop Loss", "止损"])

    lot = _lot_size(ticker)
    # Manual override (e.g. broker real-time) wins; else the delayed yfinance price.
    price = price if price is not None else live_price(ticker)

    # Backstop: a level wildly off the current price (a $2 "target" for a $328
    # stock) is almost certainly a misparse — drop it rather than emit a nonsense
    # order ladder. Loose 0.1×–10× band only kills garbage, not real targets.
    if price:
        if target is not None and not (0.1 * price <= target <= 10 * price):
            target = None
        if stop is not None and not (0.1 * price <= stop <= 10 * price):
            stop = None
    pnl = None
    if cost and shares and price is not None:
        pnl = {"abs": round((price - cost) * shares, 2), "pct": round((price / cost - 1) * 100, 2)}

    plan = {
        "ticker": ticker, "signal": signal, "action": action,
        "price": price, "cost": cost, "shares": shares, "budget": budget,
        "pnl": pnl, "target": target, "stop": stop,
        "market": "A" if lot > 1 else "US", "lot_size": lot,
        "orders": [], "notes": [],
    }
    if price is None:
        plan["notes"].append({"type": "no_price"})
        return plan

    # Sell trims harder than a mere Underweight tilt.
    trim_pct = 0.70 if action_raw == "SELL" else 0.55
    plan["orders"], plan["notes"] = _orders(action, price, cost, shares, target, stop, trim_pct, lot, budget)
    return plan
