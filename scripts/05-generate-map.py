#!/usr/bin/env python3
"""
05-generate-map.py

Generates a single self-contained static HTML evidence map from the
outputs of scripts 02 and 03. No build step, no server: the file opens
from disk and can later be dropped onto GitHub Pages or Cloudflare
Pages unchanged.

Layers:
  - lifetime AIS track (decimated, quiet grey)
  - paired voyages at full resolution (copper), from voyages CSV
  - dwell markers (Pori / Murmansk) with duration popups
Side panel: findings summary, dwell table, stated limitations.

Usage:
    python3 scripts/05-generate-map.py 9142564

Output: docs/map-arne-<imo>.html
"""

import argparse
import csv
import json
from datetime import datetime, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
RAW_DIR = REPO_ROOT / "data" / "raw"
PROCESSED_DIR = REPO_ROOT / "data" / "processed"
DOCS_DIR = REPO_ROOT / "docs"

TARGET_TRACK_POINTS = 4000  # decimation target for the lifetime track


def parse_ts(value: str) -> datetime:
    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def load_positions(imo: str) -> list[dict]:
    history_dir = RAW_DIR / f"history-{imo}"
    positions = []
    for path in sorted(history_dir.glob(f"history-{imo}-*.json")):
        data = json.loads(path.read_text())
        for pos in (data.get("data") or {}).get("positions") or []:
            lat, lon = pos.get("lat"), pos.get("lon")
            ts = pos.get("last_position_UTC") or pos.get("timestamp")
            if lat is None or lon is None or ts is None:
                continue
            positions.append({
                "ts": parse_ts(ts),
                "lat": round(float(lat), 5),
                "lon": round(float(lon), 5),
            })
    positions.sort(key=lambda p: p["ts"])
    return positions


def load_csv(path: Path) -> list[dict]:
    if not path.exists():
        raise SystemExit(f"Missing {path}. Run script 03 first.")
    with path.open() as fh:
        return list(csv.DictReader(fh))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("imo")
    args = parser.parse_args()
    imo = args.imo

    positions = load_positions(imo)
    dwells = load_csv(PROCESSED_DIR / f"dwells-{imo}.csv")
    voyages = load_csv(PROCESSED_DIR / f"voyages-{imo}.csv")

    if not positions:
        raise SystemExit("No positions loaded. Run script 02 first.")

    span_start = positions[0]["ts"]
    span_end = positions[-1]["ts"]

    # Decimated lifetime track
    step = max(1, len(positions) // TARGET_TRACK_POINTS)
    track = [[p["lat"], p["lon"]] for p in positions[::step]]

    # Full-resolution voyage segments (small padding either side)
    voyage_segments = []
    for v in voyages:
        dep = parse_ts(v["depart_utc"])
        arr = parse_ts(v["arrive_utc"])
        seg = [[p["lat"], p["lon"]] for p in positions
               if dep <= p["ts"] <= arr]
        voyage_segments.append({
            "direction": v["direction"],
            "depart_utc": v["depart_utc"],
            "arrive_utc": v["arrive_utc"],
            "transit_days": v["transit_days"],
            "coords": seg,
        })

    dwell_markers = []
    for d in dwells:
        # marker at the box centre is misleading; use the first position
        # inside the dwell window instead
        start = parse_ts(d["start_utc"])
        end = parse_ts(d["end_utc"])
        inside = [p for p in positions if start <= p["ts"] <= end]
        anchor = inside[len(inside) // 2] if inside else None
        dwell_markers.append({
            "area": d["area"],
            "start_utc": d["start_utc"],
            "end_utc": d["end_utc"],
            "duration_hours": d["duration_hours"],
            "lat": anchor["lat"] if anchor else None,
            "lon": anchor["lon"] if anchor else None,
        })

    payload = {
        "imo": imo,
        "vessel_name": "ARNE",
        "generated_utc": datetime.now(timezone.utc)
                                 .strftime("%Y-%m-%dT%H:%M:%SZ"),
        "span_start": span_start.strftime("%Y-%m-%d"),
        "span_end": span_end.strftime("%Y-%m-%d"),
        "n_positions": len(positions),
        "track": track,
        "voyages": voyage_segments,
        "dwells": dwell_markers,
    }

    html = HTML_TEMPLATE.replace("__DATA__", json.dumps(payload))
    DOCS_DIR.mkdir(parents=True, exist_ok=True)
    out_path = DOCS_DIR / f"map-arne-{imo}.html"
    out_path.write_text(html)
    print(f"Wrote {out_path.relative_to(REPO_ROOT)} "
          f"({out_path.stat().st_size / 1024:.0f} KB, "
          f"{len(track)} track points, {len(voyage_segments)} voyages, "
          f"{len(dwell_markers)} dwells)")


HTML_TEMPLATE = """<!DOCTYPE html>
<html lang="en-GB">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>M/S ARNE — Pori–Murmansk evidence map</title>
<link rel="stylesheet"
  href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css">
<script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"></script>
<style>
  :root {
    --panel-bg: #171d24;
    --panel-ink: #dfe6ec;
    --panel-muted: #8a97a3;
    --hairline: #2b3540;
    --copper: #b06a2c;
    --pori-blue: #2f6f9f;
    --murmansk-red: #a03535;
    --track-grey: #9aa4ad;
  }
  * { box-sizing: border-box; margin: 0; }
  html, body { height: 100%; }
  body {
    display: flex;
    font-family: Georgia, 'Times New Roman', serif;
    color: var(--panel-ink);
  }
  #panel {
    width: 340px;
    min-width: 300px;
    background: var(--panel-bg);
    padding: 24px 22px;
    overflow-y: auto;
  }
  #map { flex: 1; min-height: 100%; }
  h1 {
    font-size: 21px;
    font-weight: normal;
    letter-spacing: 0.01em;
    margin-bottom: 2px;
  }
  .kicker {
    font-family: 'Courier New', monospace;
    font-size: 11px;
    letter-spacing: 0.14em;
    text-transform: uppercase;
    color: var(--copper);
    margin-bottom: 10px;
  }
  .meta, td, th {
    font-family: 'Courier New', monospace;
    font-size: 11.5px;
  }
  .meta { color: var(--panel-muted); line-height: 1.7; }
  section { margin-top: 22px; }
  section h2 {
    font-family: 'Courier New', monospace;
    font-size: 11px;
    font-weight: bold;
    letter-spacing: 0.12em;
    text-transform: uppercase;
    color: var(--panel-muted);
    border-bottom: 1px solid var(--hairline);
    padding-bottom: 5px;
    margin-bottom: 9px;
  }
  p.finding { font-size: 13.5px; line-height: 1.55; margin-bottom: 9px; }
  table { width: 100%; border-collapse: collapse; }
  th, td {
    text-align: left;
    padding: 4px 6px 4px 0;
    border-bottom: 1px solid var(--hairline);
    color: var(--panel-ink);
    vertical-align: top;
  }
  th { color: var(--panel-muted); font-weight: normal; }
  .dot {
    display: inline-block; width: 8px; height: 8px;
    border-radius: 50%; margin-right: 6px;
  }
  .dot.pori { background: var(--pori-blue); }
  .dot.murmansk { background: var(--murmansk-red); }
  .swatch {
    display: inline-block; width: 18px; height: 3px;
    vertical-align: middle; margin-right: 6px;
  }
  .swatch.copper { background: var(--copper); }
  .swatch.track { background: var(--track-grey); }
  .limitations { color: var(--panel-muted); font-size: 12px;
                 line-height: 1.6; }
  label { font-family: 'Courier New', monospace; font-size: 11.5px;
          display: block; margin: 4px 0; cursor: pointer; }
  .leaflet-popup-content {
    font-family: 'Courier New', monospace; font-size: 11.5px;
  }
  @media (max-width: 720px) {
    body { flex-direction: column; }
    #panel { width: 100%; max-height: 45%; }
  }
</style>
</head>
<body>
<div id="panel">
  <div class="kicker">Vessel evidence map</div>
  <h1>M/S ARNE</h1>
  <div class="meta" id="meta"></div>

  <section>
    <h2>Findings</h2>
    <div id="findings"></div>
  </section>

  <section>
    <h2>Layers</h2>
    <label><input type="checkbox" id="toggle-track" checked>
      <span class="swatch track"></span>Lifetime track (decimated)</label>
    <label><input type="checkbox" id="toggle-voyages" checked>
      <span class="swatch copper"></span>Paired voyages (full resolution)</label>
    <label><input type="checkbox" id="toggle-dwells" checked>
      <span class="dot pori"></span>/<span class="dot murmansk"
      style="margin-left:6px"></span>Dwell periods</label>
  </section>

  <section>
    <h2>Dwell periods</h2>
    <table id="dwell-table">
      <thead><tr><th>area</th><th>start (UTC)</th><th>h</th></tr></thead>
      <tbody></tbody>
    </table>
  </section>

  <section>
    <h2>Limitations</h2>
    <div class="limitations">
      January 2023 coverage is sparse (77 positions against a monthly
      norm above 1,000); a port call that month could have been missed.
      Dwell detection requires ≥6 h at ≤1 kn inside the bounding boxes;
      brief roads calls are excluded by design. Track shown is decimated
      for file size; voyage segments are full resolution. Cargo on any
      voyage is not observable from AIS.
    </div>
  </section>
</div>
<div id="map"></div>

<script>
const D = __DATA__;

document.getElementById('meta').innerHTML =
  `IMO ${D.imo} · ${D.n_positions.toLocaleString('en-GB')} AIS positions<br>` +
  `${D.span_start} — ${D.span_end}<br>` +
  `generated ${D.generated_utc}`;

const nVoy = D.voyages.length;
const findings = document.getElementById('findings');
findings.innerHTML = nVoy > 0
  ? D.voyages.map(v =>
      `<p class="finding">Paired voyage <strong>${v.direction}</strong>: ` +
      `departed ${v.depart_utc.slice(0,10)}, arrived ` +
      `${v.arrive_utc.slice(0,10)} (${v.transit_days} days transit). ` +
      `Consistent with the around-Norway passage.</p>`).join('')
    + `<p class="finding">Murmansk calls without a preceding Pori call ` +
      `indicate ARNE served Murmansk from other origins as well: an ` +
      `occasional carrier on the copper-slag leg, not a dedicated ` +
      `shuttle.</p>`
  : `<p class="finding">No paired Pori–Murmansk voyages detected. ` +
    `Recorded as a disconfirming result.</p>`;

const map = L.map('map', { zoomControl: true });
L.tileLayer(
  'https://server.arcgisonline.com/ArcGIS/rest/services/World_Topo_Map/MapServer/tile/{z}/{y}/{x}',
  { attribution: 'Tiles © Esri — Esri, DeLorme, NAVTEQ | AIS: Datalastic',
    maxZoom: 16 }
).addTo(map);

const trackLayer = L.layerGroup().addTo(map);
L.polyline(D.track, {
  color: '#9aa4ad', weight: 1.2, opacity: 0.55
}).addTo(trackLayer);

const voyageLayer = L.layerGroup().addTo(map);
D.voyages.forEach(v => {
  const line = L.polyline(v.coords, {
    color: '#b06a2c', weight: 3, opacity: 0.95
  }).addTo(voyageLayer);
  line.bindPopup(
    `<b>${v.direction}</b><br>dep ${v.depart_utc}<br>` +
    `arr ${v.arrive_utc}<br>${v.transit_days} days`);
});

const dwellLayer = L.layerGroup().addTo(map);
const tbody = document.querySelector('#dwell-table tbody');
D.dwells.forEach(d => {
  const colour = d.area === 'pori' ? '#2f6f9f' : '#a03535';
  if (d.lat !== null) {
    L.circleMarker([d.lat, d.lon], {
      radius: 7, color: colour, fillColor: colour,
      fillOpacity: 0.85, weight: 1
    }).addTo(dwellLayer).bindPopup(
      `<b>${d.area}</b><br>${d.start_utc}<br>→ ${d.end_utc}` +
      `<br>${d.duration_hours} h`);
  }
  const tr = document.createElement('tr');
  tr.innerHTML = `<td><span class="dot ${d.area}"></span>${d.area}</td>` +
    `<td>${d.start_utc.slice(0,16).replace('T',' ')}</td>` +
    `<td>${d.duration_hours}</td>`;
  tbody.appendChild(tr);
});

// Fit to the voyage if present, otherwise the whole track
if (nVoy > 0 && D.voyages[0].coords.length > 1) {
  map.fitBounds(L.polyline(D.voyages[0].coords).getBounds().pad(0.35));
} else {
  map.fitBounds(L.polyline(D.track).getBounds().pad(0.1));
}

function wire(id, layer) {
  document.getElementById(id).addEventListener('change', e =>
    e.target.checked ? map.addLayer(layer) : map.removeLayer(layer));
}
wire('toggle-track', trackLayer);
wire('toggle-voyages', voyageLayer);
wire('toggle-dwells', dwellLayer);
</script>
</body>
</html>
"""


if __name__ == "__main__":
    main()
