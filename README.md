# Pori–Murmansk Copper Slag Run

OSINT investigation into the Nornickel Harjavalta copper slag trade from
Pori (Tahkoluoto/Mäntyluoto), Finland to Murmansk, Russia, and the
vessels that served it. Primary subject: **M/S ARNE (IMO 9142564,
MMSI 305681000)**, Antigua & Barbuda flag, general cargo, built 1998,
ex-Marneborg/Normed Istanbul, manager Alpha Shipping Co Sia (Riga).

This project is entirely separate from the Taiwan Strait cable
forensics work and from the PhD.

## Background

- Since 2022, Nornickel Harjavalta shipped copper slag (an intermediate
  from processing Russian-supplied nickel ore) from Pori back to its
  parent company in Russia — roughly six vessels per year, worth
  approximately €200 million across 2024–25 (down from €600 million
  in 2022), per Finnish customs data reported by Yle.
- The EU's 20th sanctions package (adopted 23 April 2026) imposed a
  business ban on Murmansk's commercial port. Nornickel Harjavalta
  halted the route; Vyborg, St Petersburg and Ust-Luga were named as
  possible alternatives. The Pori→Murmansk window is therefore
  **2022-01 to 2026-04**, with the live question being re-routing.
- ARNE has separate notoriety: escorted into Kiel Fjord in February
  2025 missing its port-side anchor amid the unresolved Gotland cable
  question, and tracked by the Irish Defence Forces in March 2025
  after anchoring near undersea cables. Keep the cable thread and the
  copper thread distinct.

## Open attribution question

No public source located so far directly ties ARNE to the copper slag
run — the attribution is tested, not assumed. Script 03 either
corroborates or kills it from AIS data. A zero-voyage result is a
first-class, reportable output.

## Workflow

```
scripts/01-vessel-find-check.py        # identity check (mandatory first step)
scripts/02-history-pull-monthly.py     # monthly Datalastic pulls, 2022-01 →
scripts/03-voyage-pairing.py           # dwell detection + voyage pairing
scripts/04-gfw-port-visit-intersection.py  # discover other route vessels
```

Candidates from script 04 go back through scripts 01–03 for per-vessel
confirmation. GFW coverage of general cargo vessels is treated as
incomplete: absence from the intersection is not absence from the route.

## Conventions

- IMO numbers are canonical identifiers; MMSI recorded but not trusted
  across time.
- UTC ISO 8601 timestamps; WGS84 coordinates throughout.
- kebab-case filenames; snake_case CSV columns; British English.
- Zero-position API returns are never interpreted as vessel darkness
  without a vessel_find disambiguation check.
- Failures and disconfirming results are named in text, not silently
  corrected or dropped.

## Environment

```
export DATALASTIC_API_KEY=...   # >5-month requests return 400; pull monthly
export GFW_API_TOKEN=...        # free tier
pip install requests
```

## Bounding boxes

| area | lat | lon |
|---|---|---|
| pori (Tahkoluoto/Mäntyluoto + roads) | 61.55–61.68 | 21.30–21.60 |
| murmansk (Kola Bay, port to bay mouth) | 68.90–69.20 | 32.95–33.50 |

## Data directories

- `data/raw/` — untouched API responses (gitignored if large)
- `data/processed/` — dwell tables, voyage pairings, route candidates
- `docs/` — notes, source log, reporting drafts
