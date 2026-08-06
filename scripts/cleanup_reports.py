#!/usr/bin/env python3
"""Prune old TradingAgents run artifacts under ~/.tradingagents/logs.

Deletes, by modification time older than --days:
  * logs/reports/<TICKER>_<date>_<time>/   (per-run report bundles — the bulk)
  * logs/<TICKER>/<YYYY-MM-DD>/             (per-ticker daily log folders)

NEVER touches memory/ (the reflection log — valuable) or cache/. Safe to run
daily from launchd/cron. Use --dry-run to preview.

Usage:
    python scripts/cleanup_reports.py --days 7
    python scripts/cleanup_reports.py --days 7 --dry-run
"""

from __future__ import annotations

import argparse
import re
import shutil
import time
from pathlib import Path

BASE = Path.home() / ".tradingagents" / "logs"
DATE_DIR = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _dir_size(path: Path) -> int:
    return sum(f.stat().st_size for f in path.rglob("*") if f.is_file())


def _targets(days: int):
    """Yield (path, mtime) for run dirs older than the cutoff."""
    cutoff = time.time() - days * 86400
    reports = BASE / "reports"
    if reports.is_dir():
        for d in reports.iterdir():
            if d.is_dir() and d.stat().st_mtime < cutoff:
                yield d
    if BASE.is_dir():
        for ticker_dir in BASE.iterdir():
            if not ticker_dir.is_dir() or ticker_dir.name == "reports":
                continue
            for d in ticker_dir.iterdir():
                if d.is_dir() and DATE_DIR.match(d.name) and d.stat().st_mtime < cutoff:
                    yield d


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--days", type=int, default=7, help="retention window in days (default 7)")
    ap.add_argument("--dry-run", action="store_true", help="list what would be deleted, delete nothing")
    args = ap.parse_args()

    if not BASE.is_dir():
        print(f"[cleanup] nothing to do — {BASE} does not exist")
        return

    freed = 0
    removed = 0
    stamp = time.strftime("%Y-%m-%d %H:%M:%S")
    for path in sorted(_targets(args.days)):
        size = _dir_size(path)
        freed += size
        removed += 1
        rel = path.relative_to(BASE)
        if args.dry_run:
            print(f"[cleanup] WOULD remove {rel}  ({size / 1024:.0f} KB)")
        else:
            shutil.rmtree(path, ignore_errors=True)
            print(f"[cleanup] removed {rel}  ({size / 1024:.0f} KB)")

    verb = "would free" if args.dry_run else "freed"
    print(f"[cleanup] {stamp} — {removed} dir(s), {verb} {freed / 1024 / 1024:.1f} MB "
          f"(retention {args.days}d)")


if __name__ == "__main__":
    main()
