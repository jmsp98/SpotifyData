# Dashboard Improvement Plan

Three-phase plan to bring the Spotify Listening History Dashboard to its final
state.  Every phase should be committed incrementally with a working dashboard
at each step.

---

## Phase 1 — UI Improvements

Polish the existing tabs based on user feedback.  All changes below should be
tested visually before committing.

### Global (applies to Overview, Wrapped, and any other tab with bar charts)

| # | Change | Detail |
|---|--------|--------|
| 1 | **Bar transparency** | Add `opacity=0.85` (or similar) to every `go.Bar` trace across the entire dashboard. |
| 2 | **"Other" hover text** | Where a bar segment represents aggregated remainder artists, the hover should show just `"Other"`, not `"Other - ArtistName"`. |
| 3 | **Full month names** | Anywhere a month is displayed (axis labels, stat cards, hover text), use `"July"` not `"Jul"`. Check `strftime` formats and any manual abbreviation logic. |

### Overview Tab

| # | Change | Detail |
|---|--------|--------|
| 4 | **Move day-highlight cards** | Move "Most Listened Day" and "Most Played In A Day" stat cards from their current position to **between** the "Daily Listening Behaviour" section header and the clock plots. |
| 5 | **Add week-highlight cards** | New stat cards: "Most Listened Week" (the Monday-Sunday range) and "Most Played In A Week" (play count). Format the date range as `"Monday 11th June 2025 – Sunday 17th June 2025"`. Place below the "Weekly Listening Behaviour" section header and above the weekly bar chart. Metric = total plays. |

### Wrapped Tab

| # | Change | Detail |
|---|--------|--------|
| 6 | **Album table: per-year 5+ track filter** | Album rankings on the Wrapped year view must filter to albums with 5+ unique tracks listened to **in that specific year**, not all-time. This should match the Albums tab yearly tables exactly. |
| 7 | **Shared top-10 computation** | Extract the ranking logic for top 10 artists/songs/albums into shared helper functions (in `components.py` or a small `rankings.py`). Both Wrapped and the Artists/Songs/Albums tabs should call these same functions so results are always consistent and computation is not duplicated. |
| 8 | **Discovery chart titles** | Move "Songs in {year}" and "All-Time Songs" labels to **above** their respective card boxes as subtitles (smaller text, same secondary colour, not uppercase). Currently they sit inside the box. |
| 9 | **Discovery chart margins** | Increase the bottom margin of discovery bar charts so x-axis tick labels are not clipped. |
| 10 | **Plays-by-year zero fill** | On the "plays by year" line chart for a discovery item, fill in `0` for every year **after** the first listen year that has no plays. Do NOT fill years before the first listen year (avoids misleading interpolation). |
| 11 | **Blank clock when no comparison** | When no comparison year is selected, the right listening clock should render as a blank dark box — not "All Time". When a comparison **is** selected, maintain shared polar axis limits between the two clocks. |
| 12 | **Dropdown styling — white text only** | The year/compare dropdowns (`.wrapped-dropdown`) should show selected values as plain white text. Remove all green colouring from the selected value and the checked option highlight. Pure white on dark. |

### CSS (`assets/custom.css`)

| # | Change | Detail |
|---|--------|--------|
| 13 | **`.wrapped-dropdown` overhaul** | Remove green from `.dash-dropdown-value` and `[aria-selected="true"]` / `[data-state="checked"]`. Selected options = white text on `#333` bg. Trigger value = white text. |

### Feedback Round 2 (items 14–24)

| # | Change | Detail |
|---|--------|--------|
| 14 | **Most Played In A Week fix** | Changed from total plays to show the **song** most played in any single Mon–Sun week. New `_get_most_played_in_a_week()` method in Overview. |
| 15 | **Date/date range on stat cards** | "Most Played In A Day" and "Most Played In A Week" subtitles now include the formatted date or date range in both Overview and Wrapped. |
| 16 | **Wrapped dropdown CSS fix** | Hover restored to green bg + white text. Trigger value display uses transparent bg (no green highlight). |
| 17 | **Discovery year formula** | New formula: `max(first_year_plays_over_5, first_year_95pct_cumulative)`. Updated `_find_new_discoveries` in wrapped.py. |
| 18 | **Discovery bar transparency** | Verified `opacity=0.85` applied. |
| 19 | **Discovery bar color matching** | Color map defined from all-time songs first, then reused for year songs chart. |
| 20 | **All-time discovery "Other" aggregation** | Songs with ≤1 play aggregated into grey "Other" bar. |
| 21 | **Album uniqueness fix** | All album rankings now key on `(albumName, artistName)` pair, not just `albumName`. Fixes compilation albums. Applied in `rank_top_albums`, `AlbumsTab`, Overview `_build_top_albums`, Wrapped album logic. |
| 22 | **Artists tab: "Most Played Song" column** | Added to all-time table. |
| 23 | **Albums tab: "Most Played Song" column** | Added to both all-time and year tables. |
| 24 | **Songs tab: "Most Played Day" column** | Added to all-time table (year table already had it). |

---

## Phase 2 — Landing Page

Create a welcoming, minimalistic landing page inspired by [stats.fm](https://stats.fm).
The landing page should contain **no data** — that is what the Overview tab is for.
It should feel like a polished product homepage.

### Design Direction

- **Hero section** — large, bold headline centred on screen.  Something like
  *"Your music. Your data. Your story."* with a subtle Spotify-green accent on
  one word.  Below it, a short one-line tagline:
  *"Explore a decade of listening history — every artist, song, and album."*
- **Visual flair** — a subtle animated or gradient background element (e.g. a
  green-to-transparent radial glow, or a gentle CSS waveform) to give life to
  the dark canvas without being distracting.
- **Call to action** — a single prominent "Explore your data" button (or
  similar) that navigates to the Overview tab.  Alternatively, a row of small
  icon+label cards (Overview, Wrapped, Artists, Songs, Albums, Lookup) acting as
  quick-nav tiles.
- **Friendly tone** — short, warm copy.  Think stats.fm's *"Enter a new
  dimension of music"* energy.  A few examples to choose from:
  - *"Every play tells a story."*
  - *"Dive into your listening universe."*
  - *"See your music taste evolve over time."*
- **Footer or subtle credit** — small text at the bottom:
  *"Built with data from Spotify Extended Streaming History."*

### Technical Notes

- The landing page lives in `app.py` — it is the default content shown when no
  tab is selected (or a new `"home"` nav item is added).
- Should be lightweight — pure `html.Div` / `html.H1` / CSS, no Plotly charts.
- Responsive: looks good at 1200px+ and degrades gracefully.

---

## Phase 3 — Codebase Refactor

Strip the codebase down to **only what `run_dashboard.py` needs**.  No other
Python entry point should be supported after this phase.

### 3A — Delete Dead Files

| File | Reason |
|------|--------|
| `src/pipeline/listeningpattern_song.py` | Outputs (`song_listening_per_song`, `song_listening_overall`) unused by dashboard |
| `src/pipeline/remix.py` | Remix aggregation outputs never included in `get_all_data()` |
| `src/pipeline/catalog.py` | `artist_catalog` built but never read by any tab |
| `src/pipeline/outputs.py` | CSV saving — dashboard always passes `save=False` |
| `test_catalog.py` (root) | Standalone test script |
| `tests/` (entire directory) | All tests test old pipeline behaviour being replaced |

### 3B — Remove Dead Pipeline Steps from `runner.py`

| Method | Reason |
|--------|--------|
| `save_all()` and all `_save_*()` helpers | No CSV output needed |
| `_filter_by_min_plays()` | Only used by save path |
| `_compute_song_listening_patterns()` | Outputs unused |
| `_compute_remix_aggregations()` | Outputs never exposed |
| `_build_catalog()` | Output unused |
| `_frequent_songs` / `_frequent_artists` properties | Only used by save path |

### 3C — Remove Unused Data Keys from `get_all_data()`

8 of 20 keys are never read by any dashboard tab:

| Key | Produced by |
|-----|-------------|
| `all_plays` | runner (raw pre-filter DataFrame) |
| `plays_per_day` | Aggregator |
| `plays_per_month` | Aggregator |
| `plays_per_artist_month` | Aggregator |
| `artist_catalog` | CatalogBuilder |
| `song_listening_per_song` | SongListeningPatternAnalyser |
| `song_listening_overall` | SongListeningPatternAnalyser |
| `config` | runner |

Stop computing these entirely — remove from `Aggregator.compute_all()` where
applicable and from `get_all_data()`.

### 3D — Remove Dead Dashboard Code

| Location | Item |
|----------|------|
| `components.py` | `create_chart_container()` — never called |
| `components.py` | `create_dropdown()` — never called |
| `components.py` | `generate_gradient_colours()` — never called |
| `theme.py` | `GREEN_LIGHT` — never referenced |
| `theme.py` | `TEXT_MUTED` — never referenced |

### 3E — Clean Up Dead Imports

| File | Import to remove |
|------|-----------------|
| `runner.py` | `from src.pipeline.outputs import save_csv` |
| `runner.py` | `from src.pipeline.remix import Remixer` |
| `runner.py` | `from src.pipeline.listeningpattern_song import ...` |
| `runner.py` | `from src.pipeline.catalog import CatalogBuilder` |
| `artists.py` | `State` (unused) |
| `songs.py` | `State` (unused) |
| `albums.py` | `State` (unused) |

### 3F — Remove Dead Config Options

| Config key | Reason |
|------------|--------|
| `min_plays_for_top_songs` | Only used in save path |
| `min_plays_for_top_artists` | Only used in save path |
| `remix_separator` | Remix pipeline is dead |
| `calculate_remix_data` | Remix pipeline is dead |

### 3G — Remove Unnecessary Dependencies

| Package | Reason |
|---------|--------|
| `matplotlib` | Never imported anywhere |
| `seaborn` | Never imported anywhere |

Also evaluate whether `pycountry` and `pytz` are still needed (they are only
used when `adjust_timezone=True`; if we keep that feature, keep the deps).

### 3H — Simplify Over-Engineered Abstractions

- **`RunPipeline` class**: Consider simplifying to a function or slimmer class
  now that half its methods are removed.  It stores every intermediate result as
  a property — after cleanup, evaluate whether a simple procedural
  `run_pipeline() -> dict` function would be clearer.
- **`Aggregator` public methods**: After removing unused aggregations, make
  remaining single-use methods private (`_plays_per_song()` etc.) since they are
  only called from `compute_all()`.
- **Cache invalidation**: Review whether the pickle cache still works correctly
  after pipeline slimming — reprocess once and verify.

### 3I — Final Cleanup

- Delete any empty `__init__.py` that no longer has a package beneath it.
- Remove `data/output/` directory if it exists (CSV artefacts).
- Update `requirements.txt` to reflect removed packages.
- Verify `run_dashboard.py` and `run_dashboard.py --reprocess` both work.
- Run Black formatter across entire codebase.

---

## Ordering

1. **Phase 1** first — visual improvements while the pipeline is stable.
2. **Phase 2** next — landing page is additive, no risk.
3. **Phase 3** last — refactoring the pipeline is the riskiest change; having
   the UI finalised first means we know exactly what data the dashboard needs.
