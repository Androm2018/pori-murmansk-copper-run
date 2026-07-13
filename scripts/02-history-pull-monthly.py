#!/usr/bin/env python3
"""
02-history-pull-monthly.py

Pulls AIS position history for a vessel from the Datalastic
vessel_history endpoint in monthly windows (requests spanning more than
roughly five months return 400 errors, so we never ask for more than
one month at a time).

Default window: 2022-01-01 to the end of the current month, covering
the full Nornickel Harjavalta copper slag trade (2022 to April 2026)
plus the post-sanctions period, to catch any re-routing to Vyborg,
St Petersburg or Ust-Luga.

Usage:
    export DATALASTIC_API_KEY=...
    python3 scripts/02-history-pull-monthly.py 9142564
    python3 scripts/02-history-pull-monthly.py 9142564 --from 2022-01 --to 2026-07

Output: data/raw/history-<imo>/history-<imo>-YYYY-MM.json
        (existing monthly files are skipped, so re-runs are cheap)
"""

import argparse
import calendar
import json
import os
import sys
import time
from datetime import date
from pathlib import Path

import requests

API_BASE = "https://api.datalastic.com/api/v0"
API_KEY = os.environ.get("DATALASTIC_API_KEY")

REPO_ROOT = Path(__file__).resolve().parents[1]
RAW_DIR = REPO_ROOT / "data" / "raw"


def month_range(start: str, end: str):
    """Yield (from_iso, to_iso, label) for each month between two YYYY-MM strings."""
    sy, sm = (int(x) for x in start.split("-"))
    ey, em = (int(x) for x in end.split("-"))
    y, m = sy, sm
    while (y, m) <= (ey, em):
        last_day = calendar.monthrange(y, m)[1]
        yield (
            f"{y:04d}-{m:02d}-01",
            f"{y:04d}-{m:02d}-{last_day:02d}",
            f"{y:04d}-{m:02d}",
        )
        m += 1
        if m == 13:
            y, m = y + 1, 1


def pull_month(imo: str, date_from: str, date_to: str) -> dict:
    resp = requests.get(
        f"{API_BASE}/vessel_history",
        params={
            "api-key": API_KEY,
            "imo": imo,
            "from": date_from,
            "to": date_to,
        },
        timeout=120,
    )
    resp.raise_for_status()
    return resp.json()


def main() -> None:
    if not API_KEY:
        sys.exit("DATALASTIC_API_KEY is not set in this shell.")

    parser = argparse.ArgumentParser()
    parser.add_argument("imo")
    parser.add_argument("--from", dest="date_from", default="2022-01")
    parser.add_argument("--to", dest="date_to",
                        default=date.today().strftime("%Y-%m"))
    args = parser.parse_args()

    out_dir = RAW_DIR / f"history-{args.imo}"
    out_dir.mkdir(parents=True, exist_ok=True)

    total_positions = 0
    empty_months = []

    for date_from, date_to, label in month_range(args.date_from, args.date_to):
        out_path = out_dir / f"history-{args.imo}-{label}.json"
        if out_path.exists():
            print(f"{label}: already pulled, skipping")
            continue

        print(f"{label}: pulling {date_from} .. {date_to}")
        try:
            data = pull_month(args.imo, date_from, date_to)
        except requests.HTTPError as exc:
            print(f"{label}: HTTP error {exc}. Stopping so the failure "
                  "is visible rather than silently skipped.")
            raise

        out_path.write_text(json.dumps(data, indent=2))

        positions = (data.get("data") or {}).get("positions") or []
        total_positions += len(positions)
        if not positions:
            empty_months.append(label)
        print(f"{label}: {len(positions)} positions")

        time.sleep(1)  # be polite to the API

    print(f"\nTotal positions pulled: {total_positions}")
    if empty_months:
        print("Months with zero positions (VERIFY before interpreting as "
              "AIS darkness — zero-position returns are not absence; "
              "re-run 01-vessel-find-check.py and check key validity):")
        for label in empty_months:
            print(f"  {label}")


if __name__ == "__main__":
    main()
