# Job Hunter Agent

![Testes](https://github.com/eduardoborgesbrandao/Agente_Vagas/actions/workflows/testes.yml/badge.svg)

An automated agent that collects internship and junior job listings every night, scores each one against my profile with Google Gemini, and sends only the best matches to Telegram.

## The problem

Searching for internships by hand is slow and inconsistent. Job boards show hundreds of irrelevant listings, and good openings close within days. Checking rarely means missing them; checking often means wasting hours on jobs that don't fit.

## How it works

```mermaid
flowchart LR
    A[Sources<br/>Gupy · Greenhouse<br/>Amazon] --> B[Normalize<br/>+ last-30h filter]
    B --> C{Seen before?<br/>SQLite}
    C -- yes --> X[skip]
    C -- no --> D[Gemini scores 0–100<br/>JSON output]
    D -- score ≥ 75 --> E[Priority queue<br/>tech companies first]
    D -- score < 75 --> R[rejected]
    E --> F[Telegram<br/>max 7 per day]
    A -. source failed .-> G[Telegram alert<br/>+ red run in Actions]
```

1. **Collect.** Each source has its own fetcher and a pure parser that turns the response into a standard job record. Gupy, Greenhouse (11 companies) and Amazon.
2. **Deduplicate.** Every job ever seen is stored in SQLite, so the same opening never triggers two alerts. The database is carried between runs with the GitHub Actions cache.
3. **Score.** Gemini acts as a technical recruiter: it reads the job and my profile and returns `{"match_score", "tech_core", "motivo"}`. Hard rules in the system prompt (non-tech roles, wrong degree, wrong location) force a low score. Calls are spaced a few seconds apart to stay under the free-tier per-minute limit; a 429 or 5xx gets up to three retries with growing waits (honoring the `retryDelay` Gemini sends back). If the daily quota runs out, the remaining jobs are left out of the database so the next run picks them up.
4. **Notify.** Jobs above the threshold go to a queue ordered by tech-first, then score, and up to 7 per day are sent to Telegram.

## Failing loudly

An earlier version caught every error and returned an empty list, so when Gupy changed its API the agent kept running "successfully" while silently returning zero Gupy jobs. Now:

- each source reports its own status (`OK`, `HTTP 404`, `timeout`...);
- any broken source triggers a Telegram alert naming it;
- the Actions run turns red when every source fails or every Gemini call fails;
- a missing profile stops the run instead of scoring jobs blind.

## Sources

| Source | How it's read |
|---|---|
| Gupy | Job search page of `portal.gupy.io` (the results come embedded as JSON in `__NEXT_DATA__`) |
| Greenhouse | Public Job Board API, one request per company |
| Amazon | `amazon.jobs` search JSON |

Only public, unauthenticated pages are read, once a day.

## Running it

**On GitHub Actions** (how it runs for me): it runs every night at 01:00 UTC and can be started manually from the Actions tab. Configure in *Settings → Secrets and variables → Actions*:

| Secret | What it is |
|---|---|
| `GEMINI_API_KEY` | Google AI Studio key |
| `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID` | Bot that sends the messages (without them, messages are printed instead) |
| `PERFIL_TXT` | Your profile in free text (see `perfil.example.txt`) |

Optional variable `GEMINI_MODEL` overrides the default model (`gemini-2.5-flash`).

**Locally:**

```bash
pip install -r requirements-dev.txt
cp perfil.example.txt perfil.txt    # then describe yourself
echo "GEMINI_API_KEY=..." > .env
python main.py
python -m pytest -q                 # tests run without network or keys
```

## Project structure

```
main.py               orchestration: profile → collect → score → notify
config/               thresholds, model, profile path
src/scraper.py        one fetcher + one pure parser per source
src/analise.py        Gemini call, JSON cleaning and validation
src/database.py       SQLite: dedup, queue, daily limit
src/notificador.py    Telegram messages and alerts (HTML-escaped)
tests/                pytest suite, runs on every push and pull request
```

## Tech stack

Python 3.11 · Google Gemini (`google-genai`) · SQLite · Telegram Bot API · GitHub Actions (schedule, cache, CI) · pytest
