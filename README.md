# Lead Hunter 🔎

[![CI](https://github.com/Janutoo/lead-hunter/actions/workflows/tests.yml/badge.svg)](https://github.com/Janutoo/lead-hunter/actions/workflows/tests.yml)

A self-hosted web app that finds **real local businesses that may need a website**: restaurants,
hotels, guesthouses, tour operators and service companies. It pulls businesses from open map data,
checks whether each one has a working website, scores the lead and prepares a short first-contact
message for a human to review.

I built it to find clients for a small web studio. It covers **Poland only**: the catalog ships Polish
cities and industries, and more are added in YAML, without code changes.

The repository contains **no lead data**. Your database starts empty, fills up from your own searches
and stays on your machine (`backend/data/`, git-ignored). Download your leads at any time as Excel or CSV.

> The dashboard is available in **Polish and English**: switch with the PL/EN buttons in the sidebar
> (the first visit follows your browser's language). Message templates and detailed docs are in Polish.

## What it does

- **Finds businesses in open data:** OpenStreetMap (Overpass API) and Overture Maps, which adds many
  phone numbers and Facebook pages. No Google Maps scraping.
- **Removes duplicates** across sources by shared phone, social profile, domain, or name plus distance.
- **Checks websites safely:** working, dead, parked domain, social media only or directory listings only.
  Every fetch is SSRF-protected and the evidence is stored with the lead.
- **Never claims "no website" blindly.** It reports how hard it looked, on an evidence ladder:
  sources → guessed domains → search engine (optional) → manual check.
- **Scores each lead 0–100** with a plain-language explanation of the score.
- **Exports** to Excel and CSV, and drafts a WhatsApp message (template or AI) with a `wa.me` link.
  Nothing is ever sent automatically.
- **Discovers opportunities city by city**, on demand or on a schedule.

## How it works

```
OSM (Overpass) ─┐
                ├─► normalize ─► dedup ─► upsert ─► SQLite / PostgreSQL
Overture Maps ──┘                                        │
                                                         ▼
          website verification (SSRF-safe fetch, domain probe, optional Brave / Google)
                                                         │
                                                         ▼
                          scoring ─► FastAPI ─► Next.js dashboard ─► XLSX / CSV / WhatsApp drafts
```

- **Backend:** Python 3.12, FastAPI, SQLAlchemy + Alembic, in-process job queue and scheduler, CLI.
- **Frontend:** Next.js 16 (App Router), Tailwind CSS v4, shadcn/ui.
- **Optional integrations:** Brave Search, Google Places (live lookup only, nothing stored but `place_id`),
  and AI drafts via Anthropic, OpenAI, OpenRouter or Ollama.
- **No login.** It is a local, single-user tool: Docker publishes it on `127.0.0.1` only, and every
  state-changing request needs an app header, so other websites cannot act on `localhost` for you.

## Quick start

Requirements: macOS or Linux, [uv](https://docs.astral.sh/uv/) and Node.js ≥ 20.9.

```bash
cp .env.example .env

# backend
cd backend
uv sync
uv run uvicorn app.main:app --port 8000 --reload --reload-dir app

# frontend (second terminal)
cd web
npm install
npm run dev        # http://localhost:3000
```

With no API keys at all you get discovery, verification, scoring, exports and template messages.
All settings are listed in [`.env.example`](.env.example).

Docker:

```bash
docker compose up --build
```

## CLI

```bash
cd backend
uv run hunter discover --country PL --city Gdańsk --industry restaurants --max 100
uv run hunter discover --country PL --industry restaurants --smart     # every city in turn
uv run hunter export --country PL --city Gdańsk --view best --out gdansk.xlsx
uv run hunter stats --country PL --top 20
```

## Tests and lint

```bash
cd backend && uv run pytest              # unit + integration tests, no network
cd backend && uv run pytest -m live      # tests against real data (network)
cd backend && uv run ruff check app tests && uv run ruff format --check app tests
cd web && npm run lint && npm run typecheck && npm run build
```

CI runs the same checks on every push and pull request.

## Project layout

```
backend/app/
  api/routes/     HTTP API, one module per area (leads, jobs, exports, verification, …)
  catalog/        countries, cities, industries (YAML), OSM/Overture mapping, scoring weights,
                  English translations of server texts (translations_en.yaml)
  providers/      overpass.py, overture.py – shared RawPlace interface
  pipeline/       normalize, dedup, upsert, job runner
  verification/   safe_fetch (SSRF), page signals, domain probe, classification engine, Brave
  scoring/        score with explanation
  ai/             Anthropic and OpenAI-compatible providers, fact sheet → prompt
  exports/        CSV / XLSX
  worker/         job queue and scheduler
web/src/          Next.js dashboard
docs/             data sources and compliance (Polish)
```

Add a city in `backend/app/catalog/locations/pl.yaml` and an industry in `industries.yaml`
(with `label_pl` and `label_en`).

## Data and compliance

Business data comes from OpenStreetMap (© OpenStreetMap contributors, ODbL) and Overture Maps.
Google and Brave results are used live and not stored, except Google's `place_id`.
See [docs/compliance.md](docs/compliance.md) and [docs/providers.md](docs/providers.md).

## License

[PolyForm Noncommercial 1.0.0](LICENSE): free for personal, educational and other noncommercial use.
For commercial use, contact the author ([@Janutoo](https://github.com/Janutoo)).
The map data keeps its own licences (ODbL for OpenStreetMap, see above).
