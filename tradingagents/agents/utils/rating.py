"""Shared 5-tier rating vocabulary and a deterministic heuristic parser.

The same five-tier scale (Buy, Overweight, Hold, Underweight, Sell) is used by:
- The Research Manager (investment plan recommendation)
- The Portfolio Manager (final position decision)
- The signal processor (rating extracted for downstream consumers)
- The memory log (rating tag stored alongside each decision entry)

Centralising it here avoids drift between those call sites.
"""

from __future__ import annotations

import re

# Canonical, ordered 5-tier scale (most bullish to most bearish).
RATINGS_5_TIER: tuple[str, ...] = (
    "Buy", "Overweight", "Hold", "Underweight", "Sell",
)

_RATING_SET = {r.lower() for r in RATINGS_5_TIER}

# Matches an explicit rating label followed by an (always English) rating word.
# Handles both the English render ("**Rating**: X") and the Chinese free-text
# fallback ("评级：**X**"): the label keyword may be English or 中文, the
# separator an ASCII or fullwidth colon/hyphen, with optional markdown bold.
_RATING_LABEL_RE = re.compile(
    r"(?:rating|评级|評級)[\s*]*[:：\-—][\s*]*([A-Za-z]+)", re.IGNORECASE
)

# Any bare rating word, bounded so it isn't a substring of a larger Latin word.
_RATING_WORD_RE = re.compile(
    r"(?<![A-Za-z])(" + "|".join(RATINGS_5_TIER) + r")(?![A-Za-z])", re.IGNORECASE
)

# Negations that flip a rating word's meaning ("不是Hold", "不选Sell", "not a Buy").
_NEGATORS = ("不", "非", "未", "否", "no", "not", "n't")


def parse_rating(text: str, default: str = "Hold") -> str:
    """Heuristically extract a 5-tier rating from prose text.

    Two-pass strategy:
    1. Look for an explicit rating label ("Rating: X" or "评级：X"), which is
       authoritative — the PM always emits one.
    2. Fall back to the first 5-tier rating word not immediately negated (so
       "不是Hold" / "不选Sell" in Chinese prose don't get mistaken for the call).

    Returns a Title-cased rating string, or ``default`` if no rating word appears.
    """
    for line in text.splitlines():
        m = _RATING_LABEL_RE.search(line)
        if m and m.group(1).lower() in _RATING_SET:
            return m.group(1).capitalize()

    for m in _RATING_WORD_RE.finditer(text):
        prefix = text[max(0, m.start() - 3):m.start()].lower()
        if any(neg in prefix for neg in _NEGATORS):
            continue
        return m.group(1).capitalize()

    return default
