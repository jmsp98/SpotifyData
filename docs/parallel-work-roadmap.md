# Parallel Work Roadmap

Status snapshot: work is underway. As checked on 21 December 2026, the eight
implementation and research PRs below are open; PRs #110 and #111 target the
`next-hourly` branch rather than `main`. Their current PRs and linked issues
remain the source of truth for scope, status and merge readiness. This roadmap
preserves the plan discussed after PR #103; its proposed steps and assessments
are historical, not claims that work is still unstarted or has been validated.
The separate [investigation findings](parallel-investigation-findings.md)
record the six read-only investigations at their own stated code snapshot.

## Goals and guardrails

- Prioritise trustworthy analytics, useful exploration and an offline-first
  dashboard. Work with synthetic histories; keep personal data and caches local.
- Use separate branches and worktrees for independent work. Open separate PRs
  where identified below; parallel worktrees do not automatically mean separate
  PRs. Integrate and verify the combined changes before recommending merges.
- Assign shared dashboard registration and navigation changes to a coordinating
  owner. Agree shared interfaces before dependent agents start implementation.
- Never silently delete or deduplicate listening records, or imply observed
  dates prove a complete history. Keep routine diagnostics unobtrusive.
- Do not scan installed applications. Use the existing Playwright Chromium for
  browser tests.

## Reconcile Completed Work

The original plan called for an independent workstream to compare each issue's
acceptance criteria with the merged implementation and tests. The entries
below are historical assessments, not a current reconciliation or closure
decision; check the issues and evidence before closing anything.

| Issue | Review |
| --- | --- |
| [#21](https://github.com/jmsp98/SpotifyData/issues/21) | Shared date filtering. PR #103 covers the remaining main views; the selected-period clock is unavailable pending a correctness fix. Decide whether this is a closure blocker and track the limitation. |
| [#70](https://github.com/jmsp98/SpotifyData/issues/70) | Coverage and limitations. Merged work appears to satisfy the milestone. |
| [#76](https://github.com/jmsp98/SpotifyData/issues/76) | Rediscover. Check the milestone against PRs #102 and #103. |
| [#83](https://github.com/jmsp98/SpotifyData/issues/83) | Day timeline. Check PR #101; session integration is deferred to #15. |
| [#65](https://github.com/jmsp98/SpotifyData/issues/65) | Lookup first observations. Reconcile against merged PR #88. |
| [#68](https://github.com/jmsp98/SpotifyData/issues/68) | Dashboard benchmarks. Reconcile against merged PR #89. |

## Implementation and Research PRs

The original plan proposed these eight boundaries, subject to confirming scope
and feasibility. The PR links and open status were checked on 21 December 2026;
they do not imply approval, successful integration or readiness to merge.

| Plan | PR | Scope | Planned dependencies |
| --- | --- | --- | --- |
| A | [#105](https://github.com/jmsp98/SpotifyData/pull/105) | Correct hourly listening allocation and provide a shared calculation, with cache invalidation and synthetic pipeline tests. | None. Agree the calculation contract before B and C. |
| B | [#111](https://github.com/jmsp98/SpotifyData/pull/111) | Restore and correct Overview clocks for all-time and selected periods. | A; develop against its agreed interface and merge after A. |
| C | [#110](https://github.com/jmsp98/SpotifyData/pull/110) | Correct Your Music in Full clocks while retaining its independent year controls. | A; develop in parallel with B and merge after A. |
| D | [#109](https://github.com/jmsp98/SpotifyData/pull/109) | [#75](https://github.com/jmsp98/SpotifyData/issues/75): navigate from artist and song rankings to the right Lookup profiles. | None; coordinate profile navigation with E. |
| E | [#108](https://github.com/jmsp98/SpotifyData/pull/108) | [#71](https://github.com/jmsp98/SpotifyData/issues/71): explore observed returns after long gaps, with before-and-after evidence and profile links. | None; coordinate navigation with D. |
| F | [#107](https://github.com/jmsp98/SpotifyData/pull/107) | [#15](https://github.com/jmsp98/SpotifyData/issues/15): listening sessions with a 30-minute inactivity threshold and date-filtered statistics. | #14 is closed; confirm implementation prerequisites. |
| G | [#106](https://github.com/jmsp98/SpotifyData/pull/106) | [#19](https://github.com/jmsp98/SpotifyData/issues/19): platform and shuffle breakdowns, including transparent unknown values and date filtering. | #14 is closed; confirm implementation prerequisites. |
| H | [#104](https://github.com/jmsp98/SpotifyData/pull/104) | [#66](https://github.com/jmsp98/SpotifyData/issues/66): investigate and document timezone semantics, migration and trade-offs, without silently changing existing results. | None; coordinate findings with A. |

### Hourly Calculation Decisions

The following captures the original plan's assessment and proposed direction,
not a description of the current PR implementations or their agreed semantics.

The current hourly allocation appears to treat record-end timestamps as starts;
existing clocks also use inconsistent time bases and averaging conventions.
PR #103 leaves the selected-period clock unavailable rather than showing a
misleading comparison. Confirm the defects with synthetic boundary tests before
changing the calculation.

The proposed direction is to allocate each interval `[end - duration, end)`
across hour boundaries, retaining the existing inclusive UTC record-end date
filter. Consider averaging over calendar days in the observed span, including
silent days, rather than active days or a fixed denominator. Define how records
crossing a selected period's boundary contribute. Test duration conservation,
midnight and year boundaries, empty data, daylight-saving transitions where
applicable, and cache invalidation.

**Originally still to agree:** the display timezone and fallback, the denominator
for each comparison, boundary semantics and any migration of historical values.
A chosen display timezone does not establish where the listener was historically.
Do not silently change existing metric definitions; coordinate with #66.

### Feature Details

- **Ranking navigation:** retain selected-period context where supported,
  distinguish identical song titles by artist, and support pointer and keyboard
  access, unavailable selections and returning to rankings.
- **Observed returns:** distinguish an observed historical gap and return from
  Rediscover's music absent up to the latest observation. Make thresholds and
  evidence clear without claiming missing history proves absence.
- **Sessions:** distinguish listening time from elapsed session duration;
  define overlaps and boundaries and test gaps around 30 minutes.
- **Platform and shuffle:** label measures clearly and avoid counting missing
  or unrecognised values as a definite shuffle state.

## Parallel Investigations

These read-only workstreams were planned alongside implementation to prepare a
later batch. Their evidence and recommendations are preserved in the separate
[findings note](parallel-investigation-findings.md); they are not approvals to
change behaviour or create speculative issues.

| Issue | Question |
| --- | --- |
| [#69](https://github.com/jmsp98/SpotifyData/issues/69) | Are artist credits and collaborations attributed correctly? |
| [#74](https://github.com/jmsp98/SpotifyData/issues/74) | Is the five-track album eligibility threshold appropriate? |
| [#67](https://github.com/jmsp98/SpotifyData/issues/67) | Are short listens being confused with reported skips? |
| [#72](https://github.com/jmsp98/SpotifyData/issues/72) | How should listeners browse beyond the top ten? |
| [#73](https://github.com/jmsp98/SpotifyData/issues/73) | What evidence belongs in an individual album profile? |
| [#79](https://github.com/jmsp98/SpotifyData/issues/79) | How could Overview become more insight-led? |

## Coordination and Verification

The original plan set out the following coordination and verification, not a
claim that any combined integration or review has already succeeded:

- Start A, D, E, F, G, H, issue reconciliation and the six investigations in
  parallel where capacity allows. Start B and C after A's interface is agreed;
  their PRs depend on A even if developed concurrently.
- Explicitly assign ownership of shared files and resolve integration conflicts
  without overwriting existing work or uncommitted changes. Base new work on
  current merged `main`, not stale slice worktrees.
- For each implementation PR, run relevant synthetic unit and integration
  tests, formatting checks and independent review. Include desktop and mobile
  browser checks where the UI changes, plus missing and incomplete-data cases.
- Run a combined integration check in a separate worktree before recommending
  merges. State any unverified launcher, online appearance or other limitations.

## Later Batches

Potential follow-ups include broader music browsing and album profiles;
listening loyalty, discoveries and milestones; musical evolution; an
insight-led Overview; and the local classification programme. Keep the larger
classification work separate until its data, dependencies and validation are
understood.
