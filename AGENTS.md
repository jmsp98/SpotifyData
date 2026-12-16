# Agent Notes

Local Dash dashboard over the user's Spotify Extended Streaming History. Aimed
at non-technical users: they double-click `setup.command` then `launch.command`
and should never need a terminal.

## Architecture

```
data/raw/SpotifyExtendedStreamingHistory/*.json
  → src/pipeline/loader.py         read raw JSON
  → src/pipeline/preprocessor.py   clean, normalise track names, featured/remix artists
  → src/pipeline/aggregations.py   play counts per song/artist/album/year
  → src/pipeline/runner.py         RunPipeline.get_all_data() → dict of DataFrames
  → src/dashboard/cache.py         pickle cache, invalidated by a hash of the raw files
  → src/dashboard/app.py + tabs/   Overview, Your Music in Full, Artists, Songs, Albums, Lookup
```

Entry point: `scripts/run_dashboard.py` (`--reprocess`, `--port`, `--debug`).

## Commands

- Install: `uv sync`
- Run: `uv run python scripts/run_dashboard.py`
- Format: `uv run black .` (also enforced by pre-commit)

## Conventions

- Follow `CODING_PRINCIPLES.md`: type hints, `:param:`/`:return:` docstrings,
  `_private` helpers, small single-purpose classes.
- Albums are keyed on `(albumName, artistName)`, never on name alone.
- British English in code comments and UI text; full month names ("July").
- Never commit anything under `data/` (raw exports, cache, `data/config/` tokens).
- Run synthetic-data tests with `uv run pytest`; they do not use real history.

## Spotify terms (effective 7 January 2027)

- Never use the word "Wrapped" (or look-alikes) or Spotify marks in the app name,
  UI text, tab names or code identifiers.
- Do not use Spotify's colours, logo or the Circular typeface; the dashboard has
  its own palette in `src/dashboard/theme.py`.
- Never paste Spotify API responses (track or artist metadata) into an AI tool.
  Documentation and API definitions are fine.
- API-derived metadata may only be cached temporarily; delete it when stale or
  when the user disconnects.

## Launchers

`setup.command` (one-time, installs uv and dependencies) and `launch.command`
(runs the dashboard) must stay executable and work when double-clicked. Keep
their messages plain English.

## Agent skills

### Issue tracker

GitHub Issues. See `docs/agents/issue-tracker.md`.

### Triage labels

Use the canonical triage roles. See `docs/agents/triage-labels.md`.

### Domain docs

Single-context glossary and ADRs. See `docs/agents/domain.md`.
