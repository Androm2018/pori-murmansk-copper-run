#!/usr/bin/env python3
"""
03-voyage-pairing.py

Reads the monthly history JSON produced by 02-history-pull-monthly.py,
detects dwell periods (slow or stationary for a sustained period) inside
the Pori and Murmansk bounding boxes, and pairs them into voyages.

A "voyage" here is a Pori dwell followed by a Murmansk dwell (or the
reverse) with a gap between 4 and 25 days — generous, because the
around-Norway passage at 11 to 12 knots is roughly 9 to 10 days and
weather or intermediate calls stretch it.

This is the check that either corroborates or kills the attribution of
ARNE to the copper slag run. If it produces zero paired voyages, that
result is a first-class output and should be recorded as such, not
quietly dropped.

Usage:
    python3 scripts/03-voyage-pairing.py 9142564

Output:
    data/processed/dwells-<imo>.csv
    data/processed/voyages-<imo>.csv
"""

import argparse
import csv
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
RAW_DIR = REPO_ROOT / "data" / "raw"
PROCESSED_DIR = REPO_ROOT / "data" / "processed"

# Bounding boxes (WGS84). Deliberately generous around the harbours and
# anchorages; tighten only if false positives appear.
BOXES = {
    "pori": {  # Tahkoluoto and Mantyluoto harbours plus roads
        "lat_min": 61.55, "lat_max": 61.68,
        "lon_min": 21.30, "lon_max": 21.60,
    },
    "murmansk": {  # Kola Bay from the commercial port to the bay mouth
        "lat_min": 68.90, "lat_max": 69.20,
        "lon_min": 32.95, "lon_max": 33.50,
    },
}

DWELL_MAX_SPEED_KN = 1.0     # at or below this counts as dwelling
DWELL_MIN_HOURS = 6.0        # minimum sustained dwell to count as a call
GAP_BREAK_HOURS = 12.0       # a reporting gap longer than this breaks a dwell
VOYAGE_MIN_DAYS = 4
VOYAGE_MAX_DAYS = 25


def parse_ts(value: str) -> datetime:
    """Parse Datalastic timestamps to timezone-aware UTC datetimes."""
    value = value.replace("Z", "+00:00")
    dt = datetime.fromisoformat(value)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def in_box(lat: float, lon: float, box: dict) -> bool:
    return (box["lat_min"] <= lat <= box["lat_max"]
            and box["lon_min"] <= lon <= box["lon_max"])


def load_positions(imo: str) -> list[dict]:
    history_dir = RAW_DIR / f"history-{imo}"
    if not history_dir.exists():
        raise SystemExit(f"No history directory at {history_dir}. "
                         "Run 02-history-pull-monthly.py first.")

    positions = []
    for path in sorted(history_dir.glob(f"history-{imo}-*.json")):
        data = json.loads(path.read_text())
        for pos in (data.get("data") or {}).get("positions") or []:
            lat = pos.get("lat")
            lon = pos.get("lon")
            ts = pos.get("last_position_UTC") or pos.get("timestamp")
            if lat is None or lon is None or ts is None:
                continue
            positions.append({
                "ts": parse_ts(ts),
                "lat": float(lat),
                "lon": float(lon),
                "speed_kn": float(pos.get("speed") or 0.0),
            })
    positions.sort(key=lambda p: p["ts"])
    return positions


def detect_dwells(positions: list[dict]) -> list[dict]:
    """Sustained slow periods inside a named box."""
    dwells = []
    current = None  # {"area", "start", "end", "n_positions"}

    for pos in positions:
        area = None
        if pos["speed_kn"] <= DWELL_MAX_SPEED_KN:
            for name, box in BOXES.items():
                if in_box(pos["lat"], pos["lon"], box):
                    area = name
                    break

        if current is not None:
            gap_h = (pos["ts"] - current["end"]).total_seconds() / 3600
            if area == current["area"] and gap_h <= GAP_BREAK_HOURS:
                current["end"] = pos["ts"]
                current["n_positions"] += 1
                continue
            # dwell ended (left box, sped up, or reporting gap)
            dwells.append(current)
            current = None

        if area is not None:
            current = {"area": area, "start": pos["ts"],
                       "end": pos["ts"], "n_positions": 1}

    if current is not None:
        dwells.append(current)

    return [
        d for d in dwells
        if (d["end"] - d["start"]).total_seconds() / 3600 >= DWELL_MIN_HOURS
    ]


def pair_voyages(dwells: list[dict]) -> list[dict]:
    """Pair consecutive dwells in different areas into voyages."""
    voyages = []
    for a, b in zip(dwells, dwells[1:]):
        if a["area"] == b["area"]:
            continue
        transit = b["start"] - a["end"]
        if timedelta(days=VOYAGE_MIN_DAYS) <= transit <= timedelta(days=VOYAGE_MAX_DAYS):
            voyages.append({
                "direction": f"{a['area']}->{b['area']}",
                "depart_utc": a["end"].isoformat(),
                "arrive_utc": b["start"].isoformat(),
                "transit_days": round(transit.total_seconds() / 86400, 1),
            })
    return voyages


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("imo")
    args = parser.parse_args()

    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)

    positions = load_positions(args.imo)
    print(f"Loaded {len(positions)} positions for IMO {args.imo}")

    dwells = detect_dwells(positions)
    dwell_path = PROCESSED_DIR / f"dwells-{args.imo}.csv"
    with dwell_path.open("w", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(["area", "start_utc", "end_utc",
                         "duration_hours", "n_positions"])
        for d in dwells:
            hours = (d["end"] - d["start"]).total_seconds() / 3600
            writer.writerow([d["area"], d["start"].isoformat(),
                             d["end"].isoformat(), round(hours, 1),
                             d["n_positions"]])
    print(f"{len(dwells)} dwell periods -> {dwell_path.relative_to(REPO_ROOT)}")
    for d in dwells:
        hours = (d["end"] - d["start"]).total_seconds() / 3600
        print(f"  {d['area']:9s} {d['start']:%Y-%m-%d %H:%M} .. "
              f"{d['end']:%Y-%m-%d %H:%M}  ({hours:.1f} h)")

    voyages = pair_voyages(dwells)
    voyage_path = PROCESSED_DIR / f"voyages-{args.imo}.csv"
    with voyage_path.open("w", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(["direction", "depart_utc",
                         "arrive_utc", "transit_days"])
        for v in voyages:
            writer.writerow([v["direction"], v["depart_utc"],
                             v["arrive_utc"], v["transit_days"]])
    print(f"{len(voyages)} paired voyages -> "
          f"{voyage_path.relative_to(REPO_ROOT)}")
    for v in voyages:
        print(f"  {v['direction']:20s} dep {v['depart_utc'][:10]} "
              f"arr {v['arrive_utc'][:10]}  ({v['transit_days']} d)")

    if not voyages:
        print("\nZero paired voyages. This is a reportable disconfirming "
              "result if the history pull was complete — check the "
              "empty-months warning from script 02 before concluding.")


if __name__ == "__main__":
    main()
