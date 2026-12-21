# Overview prototype browser evaluation (#79)

## Result

The original evaluation below is a **before-fix baseline**. See the targeted
after-fix retest for current results; the full evaluation was not repeated.

**Desktop, mobile and keyboard were exercised, but the evaluation does not
establish that all #79 criteria are met.** The local research note summarises
the issue's criteria as hierarchy, desktop/mobile/keyboard evaluation,
coordination with #20, #22, #16 and genre work, and recorded options. This run
provides bounded browser evidence for the first two; the existing
[prototype evaluation](overview-prototype-evaluation.md) records options and
coordination. The issue's authoritative text was not retrieved in this offline
run, and full acceptance cannot be confirmed from that summary alone. No
production redesign or issue status change is proposed by this result.

The automated job recorded **241 passed and 108 failed of 349 checks**. All
108 failures were the return-link check's conjunction of destination focus,
visibility and no overlap; they must not be interpreted as 108 distinct
defects or as proof that the links did not scroll. A separate keyboard trace
confirmed that the artist return link changed the fragment to
`#preferences-heading` but left the active element on `BODY`, not the heading.
The job did not log the individual failure condition for every other return.

## Baseline method and scope

- One Playwright job, one headless Chromium process: Chromium 161.0.8219.4,
  Playwright 1.66.1, Python 3.12.14, macOS 15.5 arm64. The baseline prototype
  was at commit `86481e3`. Viewports are CSS pixels at the default scale.
- The merged `prototypes/overview/index.html` was opened directly via `file:`.
  It contains authored fictional fixtures; no real history, application server,
  API responses or dashboard data were loaded. The job was scripted, not a
  participant study; no facilitator or task-completion timing was involved.
- Browser routing allowed only that local file, blocked other requests and
  WebSockets, and blocked service workers. Chromium used an unlistened loopback
  proxy, disabled background networking and QUIC, and mapped DNS to failure.
  The routing log contained no blocked requests and there were no page errors.
  These are application-level controls, not an operating-system firewall.
- The job measured DOM text, focus, bounding rectangles, page width, link
  destinations and keyboard actions. It did not capture or visually inspect
  screenshots, test touch input, use an actual mobile browser or device, or
  measure contrast. Geometry is not a substitute for visual review.

## Baseline desktop and mobile

All three layouts were checked with the multiple-years fixture at 1440 x 900,
1024 x 768, 320 x 568, 390 x 844, 568 x 320 and 844 x 390. In all 18
combinations the document's measured scroll width equalled the viewport width;
the expected observed dates, leading artist, year comparison, classification
counts and milestone headline were present. All six evidence links per
combination focused their matching evidence article at a visible position not
overlapping the switcher; each milestone panel contained the all-imported-history
scope. The corresponding 108 return checks failed as described above.

The measured page heights for A/B/C were 3028/2984/3111 px at 1440 x 900 and
4774/4750/4798 px at 320 x 568. At desktop width A placed preferences and
changes side by side; B placed coverage beside the other sections and computed
it as sticky; C ordered coverage, insights, changes, preferences in both the
DOM and measured layout. At 320 px A and B stacked, and B's coverage computed
as static. These dimensions demonstrate scrolling requirements, not which
layout is easier or faster to use.

At 320 x 568 the fixed switcher measured 301 x 74 px and occupied viewport
y=482 to 556; its Previous and Next links measured about 80 x 30 and 55 x 30
px respectively. At 390 x 844 it measured 367 x 48 px, with link heights of
about 30 px. These are bounding-box measurements, not a comprehensive target
size or spacing audit. The switcher can cover underlying content and focus:
the keyboard trace below observed this directly through rectangle overlap.

At 390 x 844, each layout was also loaded with short and empty fixtures. The
script found the expected sparse comparison-unavailable, unclassified and
suppressed-claim text and two evidence panels; the empty fixture had no
observed dates, unavailable preferences/comparison/evidence and no evidence
panels. These are fixed-copy checks, not verification of calculations or every
possible invented preference or zero-denominator share.

## Baseline keyboard

- In A at 1440 x 900, Tab reached the skip link, labelled scenario select,
  six evidence links, inventory summary, six return links and previous/next
  links. The computed focus outline on these visited elements was solid 3 px
  amber; this is not a contrast measurement. Shift+Tab moved from Next to
  Previous. Space opened and closed the inventory disclosure.
- Enter on the skip link focused `main`; the next Tab reached the artist
  evidence link. Enter on that link focused the artist evidence article, and
  Tab reached its return link. Enter on the return changed the fragment to
  `#preferences-heading` but left focus on `BODY`; resuming keyboard work
  from the returned section is therefore not established.
- Enter on Previous changed A to C, preserved the full fixture in the URL and
  displayed `C / Insight-led | Multiple years`; focus after reload was `BODY`.
  The trace reached Next but did not activate it. A full reverse traversal and
  absence of all keyboard traps were not established.
- The scripted Tab, Tab, ArrowDown, Enter attempt on the native scenario select
  remained on `full` with focus on the select. It did **not** demonstrate a
  successful keyboard fixture switch; the native select interaction and focus
  after a fixture change need a real keyboard retest. Direct URL loading, not
  selector interaction, was used for the sparse and empty checks.
- At 320 x 568, sequential Tab focus on the song evidence link and two return
  links had rectangles intersecting the fixed switcher. This detects focus
  obscuration risk, not the exact amount of visible text or outline. The
  switcher's own links naturally intersect its rectangle and are not counted
  as obscured by this observation.

## Accessibility and other limits

No desktop or mobile screen reader, accessibility-tree audit, contrast
measurement, actual browser zoom, user research, or comprehensive text-wrap
and clipping review was performed. A separate CSS `zoom: 2` probe on B at
720 x 450 had no measured document overflow, but this is **not** an actual
200% browser zoom or a valid replacement for the protocol's reflow test.
Landmark and accessible-name quality, announcement of current layout and
fixture, link purpose in isolation, touch usability and full focus visibility
remain unverified. The fixed mock links are not production navigation, and
the inventory was not compared live against every current route and control.
No preference between layouts or improvement in usability is established.

## Targeted fix and retest

The baseline evidence and markup pointed to non-focusable return headings and
the fixed overlay as the principal causes. The prototype now gives the three
destination headings `tabindex="-1"` and an anchor scroll margin. On viewports
at most 700 px wide the switcher is in normal flow instead of fixed, so users
must scroll to it. Option C's grid heading also no longer stretches across its
entire row span.

The first targeted retest passed **104/108** of the original return checks.
Four failed for C's insights heading at 844 x 390: the heading had focus but
its 483 px stretched rectangle intersected the fixed switcher. After preventing
that stretch, the four passed. A final retest of **108/108** original return
checks passed on the final version across the six baseline viewport sizes,
three layouts and six full-fixture links. Each check required the expected
heading to be active, its top within the viewport and its rectangle not to
intersect the switcher. These are geometric checks, not a visual audit.

At 320 x 568, Tab traversed 17 controls through Next in each layout; none of
the non-switcher focused element rectangles intersected the now-static
switcher. Shift+Tab moved from Next to Previous. In each layout a keyboard
artist-evidence round trip focused the preferences heading, and the next Tab
reached the artist evidence link. Visited controls and returned headings had
a computed solid 3 px outline. This does not establish that the entire outline
is visible or has sufficient contrast. Switcher controls necessarily intersect
their own parent and were excluded from the overlap count.

The targeted retests used the same headless Chromium 161.0.8219.4, Playwright
1.66.1 and macOS 15.5 arm64 as the baseline, with the same local-file-only
routing, blocked WebSockets and service workers, unlistened proxy and blocked
DNS. No blocked requests or page errors were recorded. Only the original return
checks and 320 px keyboard behaviour were retested; other baseline observations
are historical, not claims about the modified page. The earlier screen-reader,
contrast, zoom, touch, fixture-selection, comprehensive focus and usability
gaps remain. The desktop switcher remains fixed, so other desktop focus
obscuration is not ruled out. No automated regression test was added because
this request limits changes to the prototype and this report; the targeted
inline checks were not saved as a reusable test.

## Commands

Commands were run from `/Users/jackpalmer/Repos/SpotifyData-batch-next-overview`.
No browser was installed or downloaded. `uv run --no-sync python -c 'import
importlib.metadata, sys; print(sys.version); print("playwright",
importlib.metadata.version("playwright"))'` created the target worktree's
ignored `.venv` and failed because Playwright was not installed there. The
existing active runtime was confirmed with `python -c 'import sys,
importlib.metadata; print(sys.executable);
print(importlib.metadata.version("playwright"))'`, which reported the active
environment and Playwright 1.66.1.

The baseline browser job was invoked as `python - <<'PY'` with a temporary inline
Python program, terminated by `PY`. It used `sync_playwright()`, one
`chromium.launch(headless=True, ...)`, a routed fresh context, `page.goto` on
the local file with variant/fixture query strings, and Playwright keyboard and
DOM-geometry checks. The inline program was not saved; this description and
the recorded results are not a fully reproducible test script. That original
evaluation used no second browser job, commits, pushes or GitHub edits.

For the fix, three further `python - <<'PY'` inline Playwright jobs were run:
the original 108 return checks plus 320 px keyboard trace, the four remaining
return failures after the grid adjustment, then the original 108 checks and
320 px keyboard trace on the final version. These inline programs were not
saved, so the description above is not a fully reproducible test script. No
real data, commits, pushes or GitHub edits were used for the fix.
