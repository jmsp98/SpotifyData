# Overview and navigation research (issue #79)

Research note for [#79 "Prototype an insight-led dashboard overview"](https://github.com/jmsp98/SpotifyData/issues/79)
(child of #5). Scope is investigation only: no redesign, no code changes, no
user research. Everything below is either a cited fact from the repo or GitHub
issue text, or is labelled as inference. Synthetic data only.

Roadmap dependency: the related `docs/music-exploration-parallel-roadmap.md`
is a proposed document on the separate `wave-roadmap` branch and is not on this
note's base. The scope here follows issue #79; do not assume the roadmap merged.

## Sources

- Issue #79 body (acceptance criteria: hierarchy, desktop/mobile/keyboard
  evaluation, coordination with #20, #22, #16 and genre work, recorded options).
- Issue #5 (parent spec: "Prefer explorable, evidence-backed insights"; "Keep the
  existing visual language"; "Its large tab modules … make changes difficult").
- Related issues, state checked with `gh issue view` against
  `jmsp98/SpotifyData` (repo open total: 35 issues at verification):
  - Open: #16 discovery, #17 skips, #20 milestones, #22 repeat listening and
    loyalty, #23 shared year-tabbed table controls, #28/#29 genre drill-down and
    filtering, #37/#38 genre classification, #72 browse beyond top ten, #73 album
    profile, #77 album runs, #78 taste change, #80/#81/#82 insight issues.
  - Closed: #7 (separate analytics from presentation), #14 (consistent play,
    skip and listening-time rules), #15 sessions, #19 platform, #21 date range
    filter, #25/#26 genres, #75 Lookup connection.
- `GLOSSARY.md` (domain terms: Record, Play, Skip, Listening time, Session,
  Discovery, Genre/Style, Unclassified, Coverage).
- `docs/agents/domain.md` (single-context glossary and ADRs; no `docs/adr/`
  directory present).
- `src/dashboard/app.py`, `src/dashboard/theme.py`, `src/dashboard/tabs/overview.py`,
  `assets/custom.css`, `docs/dashboard-performance-baseline.md`.

## Current information architecture

- Thirteen navigation entries are defined once in `NAV_ITEMS`
  (`src/dashboard/app.py:~74-106`): Home, Overview, Your Music in Full, Artists,
  Songs, Day timeline, Sessions, Platform and shuffle, Rediscover, Observed
  returns, Albums, Genres, Lookup. The same list drives the sidebar, the
  Home landing tiles (`_build_landing_page`, `app.py:948`) and tab visibility
  callbacks (`app.py:~696`). Adding a tab therefore touches one list, but the
  list has grown to 13 peers with no grouping.
- Overview is itself a long single page: summary cards, highlight cards, a
  weekly area chart, three Top-20 tables, three expandable "Details" panels,
  and two behaviour sections (`src/dashboard/tabs/overview.py:1-16` docstring;
  section headers at `overview.py:324-357`). Its title is "Overview" and it
  shows "All time" or "Selected period" (`overview.py:~290`).
- Home and Overview are distinct entries with overlapping purpose. Home is a
  landing page of tiles (`app.py:948`); Overview is the first data page.
- Two items use the same icon: Home and Overview both use `bi bi-house-fill`
  (`app.py:~76-77`). Several tabs use icons with weak semantic link to their
  label (for example `bi bi-gift-fill` for "Your Music in Full").
- Collapsed sidebar shows two-letter abbreviations (`short` values such as
  "MF", "Ar", "Se", "Rt", "Al"). These are not self-explanatory (inference from
  `NAV_ITEMS`; no user testing has been done).

## Navigation growth

- Tab modules are large: `music_in_full.py` (1915 lines), `lookup.py` (1107),
  `overview.py` (1484), `genres.py` (376). Issue #5 already records that these
  "make changes difficult to verify and maintain".
- Seven open issues would add entries or controls (#17 skips, #23 shared table
  controls, #28/#29 genre drill-down and filter, #72 search beyond top ten,
  #73 album profile, #77 album runs). Sessions (#15) and Platform (#19) already
  have tabs in code (`app.py` `NAV_ITEMS`), and the global date filter (#21) is
  closed. Taken together the open issues point to either more top-level tabs or
  deeper controls inside existing tabs. This is a tradeoff to decide, not a
  recommendation.
- Shared controls already exist: a shared period title and a shared period
  control are placed once in the page shell (`app.py:~222-236`, callbacks
  `app.py:~711`, `~734`), and the tab panels are lazily rendered and cached
  (`app.py:~188-203`, `~777-786`). Issues #16, #20 and #22 still say they should
  respond to the global selector "once available"; that wording predates the
  closure of #21. Whether the existing shared control fully satisfies those
  issues has not been verified. Any new global control must respect these panels.

## Accessibility (verified from code only)

- Sidebar is a `<nav aria-label="Main navigation">` with buttons carrying
  `aria-label`, `title` and `aria-current` (`app.py:~296-362`). `aria-current`
  is updated on navigation by a callback (`app.py:~690`).
- Collapse toggle has `aria-label`, `aria-expanded` and `aria-controls`
  (`app.py:~336-342`); the label text switches on state
  (`app.py:~579-580`).
- Focus styling exists for nav buttons and the toggle via `:focus-visible`
  (`assets/custom.css:248-250`). Some ranking controls also have focus styles
  (`custom.css:288-290`).
- Some live regions and labels exist in tabs (`returns.py:125`,
  `day.py:103`, `genres.py:202`; `songs.py:242`, `artists.py:236`).
- Gaps observed in code: decorative icons in the collapsed sidebar are hidden
  from assistive tech but the short codes are the only visible label when
  collapsed, so meaning depends on `aria-label`/`title`. Chart-based content
  (Plotly) has no text alternative in the overview layout. Contrast of
  `TEXT_SECONDARY` (#B3B3B3) on `BLACK`/`CARD_BG` has not been measured here.
  None of these are validated with assistive technology.

## Mobile and density (verified from code only)

- Below 700 px the sidebar becomes an overlay and the page margin stays at the
  collapsed width (`assets/custom.css:266-285`). Sidebar fixed width is 220 px
  expanded, 60 px collapsed (`theme.py`).
- Overview Top-20 tables use `md=4` columns, so they stack on narrow screens
  (`overview.py:605-607`). Density on mobile has not been measured.
- No browser timings were taken. The performance baseline explicitly takes no
  browser timings (`docs/dashboard-performance-baseline.md`), so no performance
  gain for any redesign can be claimed from existing evidence.

## Current insights and their owners

- Overview already contains headline coverage (stat cards), highlights, top
  lists and day/week behaviour. Its explanatory text notes UTC versus local
  date rules (`overview.py:~300`), which is consistent with the glossary's
  Session and Play definitions.
- Issue #79 asks for a hierarchy of headline coverage, musical preferences,
  changes and explainable insights. Of these, the following are owned by other
  open issues and must not be recalculated in the overview prototype:
  - Milestones: #20 (depends on #14, which is closed).
  - Repeat listening and loyalty: #22 (depends on #14).
  - Discovery / first appearance in imported history: #16 (depends on #7 and
    #14; #7 and #14 are closed).
  - Taste change: #78. Breakthrough and retention: #81. Lasting favourites:
    #80. Rank movement: #82.
  - Genre and style: #25/#26 (closed) and #28/#29/#37/#38 (open).
- Glossary constraints that any overview insight must respect: plays need
  at least 30 seconds (`GLOSSARY.md`, Play); listening time includes skips;
  Discovery "says nothing about earlier listening that is not in the export";
  Unclassified must always be shown, never hidden.

## Proposed alternatives (options only, not approved)

1. **Keep flat navigation, reorder Overview into a hierarchy.** Lowest change.
   Keeps all 13 entries. Tradeoff: the list still grows.
2. **Group navigation** into sections (for example "Overview", "Music",
   "Time", "Explore") in the sidebar. Tradeoff: needs new labels and changes
   keyboard order; grouping names are not agreed.
3. **Insight-first overview with links into detail tabs.** Headline cards each
   link to the owning tab (Lookup, Songs, Artists, Genres). Tradeoff: duplicates
   entry points; needs consistent "evidence" links.
4. **Move detail panels out of Overview** into their owning tabs, leaving
   Overview with summary and links. Tradeoff: loses one-page view that users
   may rely on; no user evidence either way.
5. **Consolidate Home and Overview.** Tradeoff: removes a tile-based entry
   point that is currently the default on launch.

No option has been validated with users. Issue #79 itself says "do not assume
inferred eras or a particular tab structure are approved".

## Visual language (existing)

- Palette in `src/dashboard/theme.py`: dark background `#14181F`, surface
  `#1A2029`, cards `#1E242E` with `#2D3643` borders, accent cyan `#22D3EE`,
  secondary amber `#F5A524`, text `#FFFFFF` and `#B3B3B3`. Chart colours are a
  20-colour list. Not Spotify colours (AGENTS.md rule respected).
- Cards use 8 px radius and 16–20 px padding (`theme.py` `STAT_CARD_STYLE`).
  Pills use 16 px radius (`overview.py:_BTN_BASE_STYLE`). Typeface is system
  font stack (`theme.py` `PLOTLY_LAYOUT`).
- Bootstrap Darkly theme and Bootstrap icons are loaded (`app.py:~140-150`).

## Spotify terms check

- Tab and page names reviewed (Overview, Your Music in Full, etc.) do not use
  "Wrapped" or Spotify marks. Any new title must keep this rule (AGENTS.md).

## Unresolved questions

- Which insights are headline, and which should be detail? Needs owner decision.
- Should Home and Overview be merged, or kept separate for launch behaviour?
- Is top-level tab count a limit the owner wants to set (for example a maximum
  before grouping is needed)?
- Mobile and keyboard behaviour of the proposed hierarchy has not been tested
  in a browser. Requires manual verification.
- Contrast ratios and screen-reader output of Plotly charts are unmeasured.
- Sparse-history states (short or single-year history) are not yet specified
  for the overview hierarchy; #20, #22 and #16 each define their own empty
  states.
- No ADR exists for navigation structure; `docs/adr/` is absent, so any
  decision would start a new record.

## Limitations

- Repository-only and GitHub-issue-only evidence. No browser run, no screen
  reader test, no user interviews, no timing. Line numbers are approximate
  where marked `~`.
