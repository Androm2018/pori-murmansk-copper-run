#!/usr/bin/env python3
"""
04-gfw-port-visit-intersection.py

Discovers candidate vessels on the Pori to Murmansk run using the
Global Fishing Watch Events API (free tier). Queries port-visit events
inside two polygons — Pori (Tahkoluoto/Mantyluoto) and Kola Bay
(Murmansk) — for 2022-01-01 to 2026-04-30 (the trade window closed by
the EU 20th sanctions package), then intersects the vessel lists.

Any vessel appearing in both areas is a candidate, ranked by how often
a Pori visit is followed by a Murmansk visit within 4 to 25 days.
Candidates then need per-vessel confirmation via Datalastic
(scripts 01 and 02) — GFW's cargo-vessel coverage should be treated as
incomplete, so absence from this output is NOT absence from the route.

Usage:
    export GFW_API_TOKEN=...
    python3 scripts/04-gfw-port-visit-intersection.py

Output:
    data/raw/gfw-port-visits-pori.json
    data/raw/gfw-port-visits-murmansk.json
    data/processed/route-candidates.csv
"""

import csv
import json
import os
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests

API_BASE = "https://gateway.api.globalfishingwatch.org/v3"
TOKEN = os.environ.get("GFW_API_TOKEN")

DATASET = "public-global-port-visits-events:latest"
DATE_FROM = "2022-01-01"
DATE_TO = "2026-04-30"

VOYAGE_MIN_DAYS = 4
VOYAGE_MAX_DAYS = 25

REPO_ROOT = Path(__file__).resolve().parents[1]
RAW_DIR = REPO_ROOT / "data" / "raw"
PROCESSED_DIR = REPO_ROOT / "data" / "processed"

# GeoJSON polygons (lon, lat order), WGS84
AREAS = {
    "pori": {
        "type": "Polygon",
        "coordinates": [[
            [21.30, 61.55], [21.60, 61.55],
            [21.60, 61.68], [21.30, 61.68],
            [21.30, 61.55],
        ]],
    },
    "murmansk": {
        "type": "Polygon",
        "coordinates": [[
            [32.95, 68.90], [33.50, 68.90],
            [33.50, 69.20], [32.95, 69.20],
            [32.95, 68.90],
        ]],
    },
}


def fetch_port_visits(geometry: dict) -> list[dict]:
    """Fetch all port-visit events inside a polygon, with pagination."""
    events = []
    offset = 0
    limit = 500
    while True:
        resp = requests.post(
            f"{API_BASE}/events",
            headers={
                "Authorization": f"Bearer {TOKEN}",
                "Content-Type": "application/json",
            },
            params={"offset": offset, "limit": limit},
            json={
                "datasets": [DATASET],
                "startDate": DATE_FROM,
                "endDate": DATE_TO,
                "geometry": geometry,
            },
            timeout=120,
        )
        resp.raise_for_status()
        payload = resp.json()
        batch = payload.get("entries", [])
        events.extend(batch)
        total = payload.get("total", len(events))
        print(f"    fetched {len(events)}/{total}")
        if len(batch) < limit or len(events) >= total:
            break
        offset += limit
        time.sleep(1)
    return events


def parse_ts(value: str) -> datetime:
    return datetime.fromisoformat(
        value.replace("Z", "+00:00")
    ).astimezone(timezone.utc)


def vessel_key(event: dict) -> tuple[str, str, str]:
    vessel = event.get("vessel") or {}
    return (
        str(vessel.get("ssvid") or ""),   # MMSI in GFW terms
        str(vessel.get("name") or ""),
        str(vessel.get("flag") or ""),
    )


def main() -> None:
    if not TOKEN:
        sys.exit("GFW_API_TOKEN is not set in this shell.")

    RAW_DIR.mkdir(parents=True, exist_ok=True)
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)

    visits_by_area: dict[str, list[dict]] = {}
    for area, geometry in AREAS.items():
        print(f"Querying GFW port visits: {area} "
              f"({DATE_FROM} .. {DATE_TO})")
        events = fetch_port_visits(geometry)
        visits_by_area[area] = events
        out_path = RAW_DIR / f"gfw-port-visits-{area}.json"
        out_path.write_text(json.dumps(events, indent=2))
        print(f"  {len(events)} events -> "
              f"{out_path.relative_to(REPO_ROOT)}")

    # Index visits per vessel per area
    per_vessel: dict[tuple, dict[str, list[datetime]]] = {}
    for area, events in visits_by_area.items():
        for event in events:
            key = vessel_key(event)
            if not key[0]:
                continue
            start = event.get("start")
            if not start:
                continue
            per_vessel.setdefault(key, {"pori": [], "murmansk": []})
            per_vessel[key][area].append(parse_ts(start))

    # Intersect and score
    candidates = []
    for key, areas in per_vessel.items():
        if not areas["pori"] or not areas["murmansk"]:
            continue
        paired = 0
        for pori_ts in sorted(areas["pori"]):
            for mmk_ts in sorted(areas["murmansk"]):
                delta = mmk_ts - pori_ts
                if (timedelta(days=VOYAGE_MIN_DAYS)
                        <= delta <= timedelta(days=VOYAGE_MAX_DAYS)):
                    paired += 1
                    break
        candidates.append({
            "mmsi": key[0],
            "vessel_name": key[1],
            "flag": key[2],
            "pori_visits": len(areas["pori"]),
            "murmansk_visits": len(areas["murmansk"]),
            "paired_pori_to_murmansk": paired,
        })

    candidates.sort(key=lambda c: c["paired_pori_to_murmansk"],
                    reverse=True)

    out_path = PROCESSED_DIR / "route-candidates.csv"
    with out_path.open("w", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=[
            "mmsi", "vessel_name", "flag", "pori_visits",
            "murmansk_visits", "paired_pori_to_murmansk",
        ])
        writer.writeheader()
        writer.writerows(candidates)

    print(f"\n{len(candidates)} vessels visited both areas -> "
          f"{out_path.relative_to(REPO_ROOT)}")
    for c in candidates[:20]:
        print(f"  {c['vessel_name']:25s} mmsi={c['mmsi']:11s} "
              f"flag={c['flag']:4s} pori={c['pori_visits']:3d} "
              f"mmk={c['murmansk_visits']:3d} "
              f"paired={c['paired_pori_to_murmansk']}")

    if not candidates:
        print("\nNo intersecting vessels found. Verify GFW coverage of "
              "general cargo vessels in these areas before treating "
              "this as a null result — absence here is not absence "
              "from the route.")


if __name__ == "__main__":
    main()
