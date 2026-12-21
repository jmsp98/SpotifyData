# Overview prototype evaluation (issue #79)

Status: design exploration, not an approved redesign. Open
`../prototypes/overview/index.html` directly in a browser. It contains only
invented, fixed examples and requires no server, dependency, network or real
history. The selector switches between multiple years, a short history and no
records. The bottom controls switch layouts; the URL retains both selections.
JavaScript is required. Nothing is persisted outside the URL.

## Question and options

Can a listener find coverage, preferences, change and explainable insights, then
reach their supporting evidence, without losing current capabilities?

| Option | Structure | Hypothesis and trade-off |
| --- | --- | --- |
| A: At a glance | Coverage first, preferences and change in adjacent panels, insights across the page | Familiar dashboard scanning; may be visually dense and requires more scrolling on a phone. |
| B: Reading desk | Sticky coverage rail with a linear detail column | Coverage remains in view on desktop; the rail competes for width and becomes another section on mobile. |
| C: Insight-led | Coverage followed by a full-width insight feed, changes, then preferences | Makes evidence-led stories prominent; changes the order and could obscure familiar rankings. |

All three expose the same fictional content. Numbered labels express the
proposed conceptual hierarchy, not an approved reading order: C deliberately
puts insights before preferences and change. None of the options proposes
inferred eras or assumes a new tab structure. Keep flat navigation, group it,
retain detail panels in Overview, or provide deeper links are open alternatives;
do not remove Home, Overview or any existing capability based on this mock-up.

## Fixture and evidence contract

- Multiple-years fixture: 120 plays, eight hours and three artists over observed
  dates in 2023 and 2024. The example artist ranking sums to 120, and the two
  year counts sum to 120. Values are authored examples, not computed from records.
- Short fixture: three plays on one observed day, with no period comparison and
  no repeat or milestone claim. The sparse suppression is an illustrative design,
  not an agreed threshold. Empty fixture: zero records and no fabricated ranks,
  trends or evidence.
- Evidence links navigate to corresponding local mock panels with measures,
  scope and caveats; return links go back to the relevant overview section. They
  do not navigate into the real app and do not prove any production deep-link
  or selected-period handoff exists.
- Plays are qualifying records of at least 30 seconds; listening time includes
  skips. Observed endpoints are not proof of complete coverage. Dates use the
  record-end convention for the example; real daily views may use local dates.
- The example classification exposes unclassified plays and does not simulate
  classification labels, ambiguous matches, multiple labels or an actual lookup.
  The short fixture has no classification; an empty denominator is not shown as
  zero coverage. The prototype performs no classification or external lookup.

## Coordination, not duplicate analytics

- **Milestones #20:** the milestone is a fixed mock, scoped to cumulative imported
  plays. Production should reuse its owning calculation and distinguish full-history
  accumulation from period presentation; no threshold calculation is added here.
- **Loyalty #22:** the repeat song and artist count are fixed mock outputs, not
  a repeat or concentration implementation. A real share needs a documented
  denominator, credit policy, ties and selected-period behaviour.
- **Discovery #16:** the first-observation example is explicitly in imported
  history, with full-history origin and period-filtered presentation as the intended
  contract. It is not the existing legacy year-discovery calculation and does not
  claim a first-ever listen. Preserve the existing year comparison.
- **Genres and styles:** reuse the existing genre work and its coverage,
  unclassified, ambiguity, measure and multi-label semantics. Do not copy its
  calculations or introduce a service here. Classification, discovery and metric
  ownership remain with their respective workstreams.
- **Change #78/#82:** the simple fixed year counts are a comparison example, not
  an endorsed change metric, causal narrative or inference of eras.

## Existing functionality

For a source-based view-by-view control and handoff inventory at main
`51cf59b`, including missing mock routes, see the
[capability inventory](overview-prototype-capability-inventory.md). It is not a
live production navigation audit.

The current `NAV_ITEMS` contains Home, Overview, Your Music in Full, Artists,
Songs, Day timeline, Sessions, Skips, Platform and shuffle, Rediscover, Observed
returns, Albums, Library, Genres and Lookup. The prototype inventories these in
its disclosure; it does not implement their navigation. Preserve the weekly
chart, top-20 tables, artist/song/album detail panels, milestones and daily and
weekly behaviour on Overview, and controls and views elsewhere, until an
explicitly approved alternative provides them.

The real shared selector offers all imported history, last 12 months, year and
custom dates. Its own explanatory copy specifies where it applies: Overview,
Artists, Songs, Albums, Library, Genres, Lookup, Sessions, Skips and Platform
and shuffle. Rediscover and Observed returns use all history; Day timeline has
its own date; Your Music in Full keeps its year comparison. The prototype's
example-history selector is not a date filter. No real filter, table, chart,
ranking, lookup, cross-tab navigation or control is implemented here.

## Evaluation protocol

These are tasks and observation criteria, not results. The separate
[browser evaluation](overview-prototype-browser-evaluation.md) records a bounded
execution and retest, not the entire protocol. Use synthetic fixtures only.
Record browser, version, operating system, viewport,
zoom, option, fixture, task, outcome, obstacle and whether a facilitator helped.
Compare layouts on the same scenarios and task order; note reading order and
how much must be scrolled, rather than asserting a density improvement.

1. **Desktop:** at approximately 1440 x 900 and 1024 x 768, for each option find
   the observed dates, leading artist, year comparison, classification coverage
   and what the milestone actually measures. Follow each evidence link and its
   return link. Note crowded areas, competing emphasis and where evidence lands.
2. **Mobile:** at 320 x 568 and 390 x 844, repeat those tasks in portrait; check
   landscape as well. Inspect horizontal overflow, text wrapping, target sizes,
   sticky/fixed elements, evidence visibility and whether the bottom switcher
   obscures content or focus. Try 200% zoom and narrow reflow.
3. **Keyboard:** without a mouse, use Tab and Shift+Tab from the address bar,
   skip link, scenario selector, evidence and return links, inventory disclosure
   and previous/next layout links. Use Enter/Space and native select keys. Check
   visible focus, sensible order, no trap, destination visibility and that the
   current option and fixture are clear. A layout or fixture switch reloads the
   page, so check the resulting focus and whether that disrupts the task.
4. **Screen reader and contrast:** inspect headings, landmarks, accessible names,
   link purpose and scenario state with at least one desktop and one mobile
   screen reader; measure text, control and focus contrast. This has not been
   verified by inspection of markup alone.
5. **Sparse and empty:** change each option to short and empty examples. Check
   that no comparison, zero-denominator share or invented preference appears;
   check unclassified and observed-span caveats. Return to the full fixture.
6. **Capability audit:** use the disclosure to compare the proposed destinations
   against current views, controls and Overview content. Record missing routes and
   filter scope; do not treat the mock inventory as functioning navigation.

For live usability research, recruit listeners separately, ask them to perform
the tasks without coaching, record consent and observations, and distinguish
their results from this protocol. No user research has been conducted here.

## Open decisions and limitations

- Which hierarchy best serves actual listeners? Are both Home and Overview
  useful, and should navigation remain flat or be grouped?
- Which existing Overview details stay inline, and what accessible deep-link and
  period handoff contracts would preserve every existing view and control?
- What evidence, minimum sample and missing-baseline rules should each owner
  approve? How should multi-artist credits, ties and uncertainty be communicated?
- How should partial imports, undated records, timezones and incomplete periods
  affect comparisons? An observed span does not establish completeness.
- What genre coverage and ambiguity detail belongs on Overview, and what remains
  in the existing genre view? No classification design is approved here.
- This prototype has no live data, real charts, actual calculations, filtering,
  app navigation or implementation performance measurements. Its fixed examples
  cannot demonstrate correctness on arbitrary histories. No browser, assistive
  technology, live usability or performance result is claimed by this document.
