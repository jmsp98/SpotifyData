# Overview prototype capability inventory (#79)

Status: source-based inventory at main `51cf59b`, not a production redesign or a
live audit. It compares all three synthetic options in
[`prototypes/overview/index.html`](../prototypes/overview/index.html) with the
dashboard as implemented at that revision. The same fictional content and mock
destinations are used by A, B and C; a name in the prototype disclosure is not
a working route. The source establishes intended controls and callbacks, not
their successful operation in a browser. No real history or API responses were
used. Conditional controls and results may depend on the imported history.

## Hierarchy and evidence

| Option | Proposed order and trade-off | Evidence status |
| --- | --- | --- |
| A: At a glance | Coverage; preferences and changes side by side at desktop width; insights below. A narrower layout stacks them. | Six full-fixture links lead to local mock panels, with return links. |
| B: Reading desk | Sticky coverage rail beside a linear preferences, changes and insights column at desktop width; coverage becomes a normal section on narrow screens. | Same local panels as A. |
| C: Insight-led | Coverage, insights, changes, preferences. CSS assigns this visual order, and JavaScript also reorders the DOM to match; this differs from the numbered conceptual labels ([source](../prototypes/overview/index.html#L57-L61), [DOM update](../prototypes/overview/index.html#L150-L160)). | Same local panels as A. |

The examples are fixed, not implementations of ranking, comparison or
classification. Full-fixture evidence panels cover artist ranking, year counts,
repeat song, cumulative milestone, first observation and classification. They
explain measures and limitations but do not open the corresponding production
view, select an identity, transfer a period or establish a return path. The
prototype's layout switcher and "Example history" fixture selector are not
dashboard controls; the selector switches among multiple years, short history
and no records, not real listening histories
([source](../prototypes/overview/index.html#L80-L85)).
See the [design evaluation](overview-prototype-evaluation.md#fixture-and-evidence-contract)
and [prototype source](../prototypes/overview/index.html) for the fixtures.

The current Overview has six summary cards, top artist/song/album highlights,
milestones, a weekly listening chart, three top-20 tables, three top-20 detail
selectors, and daily and weekly behaviour including clocks
([source](../src/dashboard/tabs/overview.py#L143-L374)). The prototype does not
provide those actual tables, charts, selectors, or their detail panels. Its
coverage card is not a link to Home's Imported history disclosure. It cannot
establish that removing or relocating any of this content preserves access.

## Production reachability and controls

`NAV_ITEMS` defines 15 sidebar entries, including Home; Home has tiles for the
other 14. The sidebar callback sets the active tab and the application lazily
builds the selected view ([navigation and routing](../src/dashboard/app.py#L76-L113),
[callbacks](../src/dashboard/app.py#L657-L817),
[landing page](../src/dashboard/app.py#L1022-L1068)). These are source routes,
not an observed desktop, mobile or keyboard journey. Every row below is named
in the prototype disclosure, but none is navigable from that disclosure.

| View | Existing content and controls to retain | Period / source |
| --- | --- | --- |
| Home | Landing tiles; Imported history disclosure with coverage, import overlap warning and conditional excluded-duration review. | Separate from shared selector; [app](../src/dashboard/app.py#L1071-L1209). |
| Overview | Summary and highlights, milestone section, weekly chart, top-20 tables, artist/song/album detail selectors, daily and weekly behaviour. | Shared; [Overview](../src/dashboard/tabs/overview.py#L283-L374). Detail selectors are clickable `html.Span` elements in source, not native buttons ([builder](../src/dashboard/tabs/overview.py#L619-L662)); keyboard operation has not been established here. |
| Your Music in Full | Year and optional comparison dropdowns; detail and discovery selections; independent artist/song year-on-year kind and search controls. | Own year selection; year-on-year uses preceding calendar year independently of optional comparison and shared period; [view](../src/dashboard/tabs/music_in_full.py#L140-L224), [comparison](../src/dashboard/year_comparison.py#L91-L124). |
| Artists | First-appearance search and page number; discovery/outcome tables; period top 10 and per-year buttons; eligible artist ranking entries open Lookup. | Shared; [view](../src/dashboard/tabs/artists.py#L53-L104), [ranking action](../src/dashboard/tabs/artists.py#L530-L575). |
| Songs | Repeat/concentration and returning/peak results; period and per-year top 10; eligible song ranking entries open Lookup. | Shared; [view](../src/dashboard/tabs/songs.py#L76-L93), [ranking action](../src/dashboard/tabs/songs.py#L195-L240). |
| Day timeline | Observed-date selector and UTC date input, day summary and chronological records. | Own UTC date; [view](../src/dashboard/tabs/day.py#L64-L109). |
| Sessions | Estimated session summary and method; no additional selector in its layout. | Shared; [view](../src/dashboard/tabs/sessions.py#L19-L119). |
| Skips | Duration-based counts, rates and UTC-hour table; no additional selector in its layout. | Shared; [view](../src/dashboard/tabs/skips.py#L20-L71), [results](../src/dashboard/tabs/skips.py#L124-L183). |
| Platform and shuffle | Separate reported-platform and shuffle breakdowns; no additional selector in its layout. | Shared; [view](../src/dashboard/tabs/platform.py#L23-L56), [results](../src/dashboard/tabs/platform.py#L134-L151). |
| Rediscover | Minimum plays and years-since-last-heard inputs, song selection and detail, conditional song-profile action. | All history; opening a profile resets shared period to all; [view](../src/dashboard/tabs/rediscover.py#L233-L310), [handoff](../src/dashboard/app.py#L819-L842). |
| Observed returns | Gap selector, detail and conditional song-profile action. | All history; opening a profile resets shared period to all; [view](../src/dashboard/tabs/returns.py#L73-L138), [handoff](../src/dashboard/app.py#L995-L1018). |
| Albums | Search observed album/artist pair; profile, period top 10 and per-year buttons; ranking entries open the profile for the shared period. | Shared; [view](../src/dashboard/tabs/albums.py#L76-L167), [ranking action](../src/dashboard/tabs/albums.py#L473-L506). |
| Library | Artist/song/album choice, search, ordering by plays/time/name, previous/next page and conditional profile actions. | Shared; [controls](../src/dashboard/tabs/library.py#L226-L293), [actions](../src/dashboard/tabs/library.py#L95-L157). |
| Genres | Styles/genres and listening-time/plays choices, classification rankings and coverage/ambiguity explanations. | Shared; [view](../src/dashboard/tabs/genres.py#L208-L270). |
| Lookup | Artist/song type, primary selection and optional comparison dropdowns with profile results. | Shared; [view](../src/dashboard/tabs/lookup.py#L194-L281). |

The shared selector offers all imported history, last 12 months, year and
custom dates. Its year and date controls appear conditionally; dates are
inclusive UTC record-end dates. Its scope is the ten views marked Shared above
([controls and copy](../src/dashboard/tabs/genres.py#L142-L205),
[visibility](../src/dashboard/app.py#L720-L743)). Ranking views also have
exclusive per-year buttons, distinct from the shared selector
([year controls](../src/dashboard/year_controls.py#L30-L57)). The shell has a
sidebar collapse toggle and optional artwork disclosure with allow/turn-off and
delete controls ([sidebar](../src/dashboard/app.py#L335-L389),
[artwork](../src/dashboard/app.py#L393-L431)). With permission, the current
dashboard artwork control requests all-time top artist names when Artists and
the artwork section are open ([callback](../src/dashboard/app.py#L469-L503)).
The underlying artwork service also supports album requests containing both
artist and album names ([API](../src/artwork.py#L228-L234),
[request](../src/artwork.py#L391-L404)); no production caller of `fetch_album`
was found at this revision. The prototype invokes neither, and #79 adds no
external service.

## Handoffs and missing links

- Artist and song rankings, and eligible Library artist/song results, can open
  Lookup for the selected identity without changing the shared period. Library
  albums open an album profile without changing it. Invalid or unavailable
  identities are not always actionable. Album rankings can open their profile;
  a year ranking still opens it for the shared period
  ([app handoffs](../src/dashboard/app.py#L844-L993),
  [album view](../src/dashboard/tabs/albums.py#L87-L108)). These are not
  links from prototype cards and do not imply every current Overview item has
  an equivalent profile handoff.
- Rediscover and Observed returns open an eligible song in Lookup with period
  reset to all. A future Overview design must explicitly decide whether to retain
  this reset or use another contract; it cannot promise universal period
  preservation ([Rediscover](../src/dashboard/app.py#L819-L842),
  [returns](../src/dashboard/app.py#L995-L1018)).
- The prototype's artist, year, song, milestone, discovery and classification
  panels are not live production destinations. Home coverage, Overview clocks,
  tables and detail selectors, and the view-specific controls above have no
  functional route from the mock. The mock also has no real shared period or
  period-aware return link. Destination, identity, scope, focus, unavailable
  result and back-navigation behaviour require explicit design and live checks.

## Sparse states and owners

The short fixture presents one artist and three plays, suppresses the year
comparison and repeat/milestone claims, and says classification is unavailable
with three unclassified plays. The empty fixture presents no dates, ranks,
comparison or evidence panels. These are authored examples, not agreed
thresholds, production logic or proof for arbitrary histories
([fixtures](../prototypes/overview/index.html#L126-L139)). Production has
different specific conditions: Overview displays an empty-period message;
milestones can report no crossings. Songs' loyalty section says "No identified
qualifying plays in this period; measures are unavailable." when there are no
qualifying plays with a song ID, even if unidentified qualifying plays exist.
For a selected non-all period with no qualifying plays, Songs separately says
"No included listening with qualifying plays in this period."
([Songs callback](../src/dashboard/tabs/songs.py#L133-L144)).
Albums distinguishes no album data from no qualifying albums; Sessions and
Observed returns have their own unavailable messages
([Overview](../src/dashboard/tabs/overview.py#L315-L328),
[milestones](../src/dashboard/milestones.py#L11-L56),
[loyalty](../src/dashboard/song_loyalty.py#L35-L48),
[albums](../src/dashboard/tabs/albums.py#L122-L150),
[sessions](../src/dashboard/tabs/sessions.py#L56-L89),
[returns](../src/dashboard/tabs/returns.py#L107-L124)). A skip-only period
is not an empty period: listening time can exist without qualifying plays
([synthetic check](../tests/test_overview_period.py#L113-L135)).

Reuse the existing milestone owner (#20), song loyalty owner (#22), artist
first-appearance/discovery work (#16), and genre classification work; do not
duplicate calculations. Their current measures are not interchangeable: song
loyalty uses reported song IDs and states its denominator; name-based rankings
use a different identity. First appearance is in imported history, not a
first-ever listen. Genre labels can overlap and unclassified listening must
remain visible. Milestone counters are cumulative across imported history even
when their displayed crossings are period-filtered. See the
[coordination contract](overview-prototype-evaluation.md#coordination-not-duplicate-analytics)
and the linked production sources above.

## Evaluation and decisions remaining

The [browser evaluation](overview-prototype-browser-evaluation.md) records a
bounded headless Chromium desktop, mobile-viewport and keyboard exercise of
the prototype, plus targeted return-link and narrow-keyboard retests. It is not
a live production inventory, visual inspection, actual mobile/touch test,
screen-reader or contrast audit, browser zoom test, participant study, or proof
of a preferred hierarchy. No browser evaluation was run for this inventory.
Recorded dimensions and focus geometry must not be restated as usability,
accessibility or performance gains.

Open decisions include A/B/C hierarchy; Home versus Overview and flat versus
grouped navigation; which details remain inline; production evidence links,
identity and period handoffs and return focus; sparse thresholds and missing
baselines; classification coverage and ambiguity; and incomplete imports,
timestamps and ties. No inferred eras or particular tab structure are approved.

The focused command `uv run --no-sync pytest tests/test_shared_period.py -k
'shared_heading_identifies_active_tab or selector_visibility_matches_scope'`
passed 25 synthetic callback cases, including the added Library and Skips
heading and visibility cases. It checks server callback responses, not rendered
navigation or keyboard operation; it uses temporary synthetic fixtures and
blocks network connections. A further focused run passed 12 tests covering a
skip-only Songs period, song loyalty and the mocked album artwork service. No
browser or full-suite checks were run for this inventory.

| #79 criterion | Evidence and remaining limit |
| --- | --- |
| Hierarchy, evidence and sparse states | A/B/C, mock evidence and short/empty examples are proposed. Real evidence handoffs and sparse policies remain undecided, not implemented. |
| Desktop, mobile and keyboard; existing views and controls | The prior report records bounded prototype checks; this document inventories production source. A live control-by-control comparison and the untested modalities remain outstanding. |
| Coordinate #20, #22, #16 and genre work without duplication or sending history | Ownership and differing scopes are recorded; no analytics or network service was added. |
| Options and decisions before redesign | Options and open decisions are recorded; no production redesign, inferred eras or new tab structure is approved. |

The evidence does not establish full acceptance or preservation of real
controls. Issue acceptance and closure are for the maintainer.
