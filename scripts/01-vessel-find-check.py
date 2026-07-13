#!/usr/bin/env python3
"""
01-vessel-find-check.py

Identity check for M/S ARNE (IMO 9142564) via the Datalastic vessel_find
endpoint. Standing rule: always run vessel_find before trusting any
vessel_history output — zero-position returns are not absence, and this
step confirms the IMO/MMSI pairing has not changed hands.

Usage:
    export DATALASTIC_API_KEY=...
    python3 scripts/01-vessel-find-check.py [IMO ...]

With no arguments, checks ARNE only. Additional IMOs (e.g. candidates
from the GFW intersection) can be passed as arguments.

Output: data/raw/vessel-find-<imo>.json
"""

import json
import os
import sys
from pathlib import Path

import requests

API_BASE = "https://api.datalastic.com/api/v0"
API_KEY = os.environ.get("DATALASTIC_API_KEY")

DEFAULT_IMOS = ["9142564"]  # ARNE

REPO_ROOT = Path(__file__).resolve().parents[1]
RAW_DIR = REPO_ROOT / "data" / "raw"


def vessel_find(imo: str) -> dict:
    resp = requests.get(
        f"{API_BASE}/vessel_find",
        params={"api-key": API_KEY, "imo": imo},
        timeout=60,
    )
    # A 401 may mean a rotated key needs re-exporting in this shell,
    # not necessarily trial expiry.
    resp.raise_for_status()
    return resp.json()


def main() -> None:
    if not API_KEY:
        sys.exit("DATALASTIC_API_KEY is not set in this shell.")

    imos = sys.argv[1:] or DEFAULT_IMOS
    RAW_DIR.mkdir(parents=True, exist_ok=True)

    for imo in imos:
        print(f"vessel_find IMO {imo} ...")
        data = vessel_find(imo)
        out_path = RAW_DIR / f"vessel-find-{imo}.json"
        out_path.write_text(json.dumps(data, indent=2))

        records = data.get("data", [])
        if not records:
            print(f"  WARNING: no records returned for IMO {imo}. "
                  "Do not treat this as vessel absence without checking "
                  "the key, endpoint status and IMO validity.")
            continue

        for rec in records:
            print(
                f"  name={rec.get('name')} "
                f"mmsi={rec.get('mmsi')} "
                f"flag={rec.get('country_iso')} "
                f"type={rec.get('type')} "
                f"dwt={rec.get('deadweight')}"
            )
        print(f"  saved -> {out_path.relative_to(REPO_ROOT)}")


if __name__ == "__main__":
    main()
