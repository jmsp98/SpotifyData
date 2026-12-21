# Parallel Exploration Delivery Plan

Status: agreed direction; execution and decisions must be checked against the
current GitHub issues. Workstreams are not a promise that every issue can be
completed in one batch. Publish independently reviewable changes as ready;
do not hold finished work for an unrelated investigation.

## Goals And Guardrails

Improve local music exploration, advance classification foundations, and
reconcile the issue tracker. Preserve existing metric definitions, historical
rankings, album identity `(albumName, artistName)`, offline operation and the
privacy of imported histories. First observations describe imported history,
not a listener's lifetime. Do not silently deduplicate records or change
artist-credit, reported-skip or time-zone policy.

Use synthetic histories for automated tests and browser journeys. Do not scan
installed applications, publish private history or build an unrestricted
production catalogue without a separate feasibility decision. Use existing
installed browser tooling; do not download another browser.

## Parallel Workstreams

| Workstream | Issues | Intended result |
| --- | --- | --- |
| Album runs | #77 | Explainable same-album runs, distinct tracks and returns, without claiming complete album listens. |
| Lasting favourites | #80 | Active days and months, observation span and peak concentration, extending existing loyalty measures. |
| Period comparison | #82 | Comparable absolute measures, shares and ranking movement with explicit denominators and unavailable states. |
| Breakthrough | #81 | Explainable sustained-listening events based on full-history first observations. |
| Retention | #81 | Follow-up windows and explicit cohort denominators; coordinate with breakthrough. |
| Taste evolution | #78 | Synthetic investigation and neutral demonstration, without asserting musical eras. |
| Overview prototype | #79 | Synthetic, reviewable prototype and navigation options; do not replace the existing overview without approval. |
| Artwork | #24 | Consent-based optional artwork, local cache and a plain-English launcher; never block offline use. |
| Classification evaluation | #37 | Reproducible coverage and accuracy evaluation, with private results kept local. |
| Catalogue feasibility | #56 | Compare resource-bounded catalogue strategies and safe publication and recovery. |
| Recording identity | #57 | Investigate evidence and conflicts across recordings and versions; avoid unverified equivalence. |
| Artist identity | #58 | Investigate aliases, namesakes, credits and reversible local confirmations. |
| Issue reconciliation | #5, #16, #17, #20, #22, #23, #38, #65-#69, #72-#74 and other open issues | Compare actual merged evidence with acceptance criteria, update dependencies and close only confirmed complete issues with evidence. |
| Acceptance gaps | Existing issues | Address small, well-defined gaps discovered during reconciliation; leave incomplete work open. |
| Integration and performance | #68 | Coordinate shared files, combined regression checks and a measured synthetic performance baseline where feasible. |

Issue #57 and #58 require more than research to close; investigation alone must
not be represented as satisfying their implementation criteria. Likewise #68
remains open if browser-rendering or other acceptance criteria are unverified.

## Working Definitions

The following are starting proposals, subject to checking existing data and
each issue's acceptance criteria. If a proposal cannot be implemented
truthfully, document the limitation rather than silently changing established
analytics or inventing a result.

- Album runs: at least three distinct observed track names with the same album
  identity. Only qualifying plays of at least 30 seconds determine adjacency;
  shorter records are ignored, while an intervening qualifying play of a
  different album or artist, or missing either identity, breaks the run. Invalid
  or overlong records are excluded upstream and cannot establish play order.
  The gap is the next play's estimated start (end minus duration) minus the
  previous play's end, and must be at most 30 minutes. Runs are rebuilt within
  the selected UTC period and may be clipped at its boundaries. Show the 20
  most recent runs at most; counts include all runs in the period.
- Favourites: report active days and months, observation span and peak-month
  plays separately instead of an opaque score.
- Breakthrough: five qualifying plays in 30 days across at least two days;
  distinguish the event date from any future data used to identify it.
- Retention: 30- and 90-day follow-up with explicit discovery cohorts and
  exclusion or disclosure of insufficient follow-up.
- Comparison: preceding equivalent period where meaningful; equal values share
  competition rank. Disclose incomplete or unequal periods and incompatible
  denominators; do not confuse entering a ranking with first observation.
- Artwork requires explicit consent, local caching and offline fallback.
- Classification investigations use bounded resources and preserve uncertainty.

## Ownership And Integration

Start independent analytical modules, research and the issue audit in parallel.
Agree interfaces before UI integration. Each feature has an isolated worktree
and non-overlapping file ownership; a designated integrator owns shared app
navigation and resolves cross-feature changes. Prototype work remains separate
from production navigation. Stacked branches are avoided where practical.
Breakthrough and retention may share a PR; related research may be grouped.
Review scope and actual dependencies rather than forcing a fixed PR count.

The issue audit checks merged code, tests and PR evidence before updating
GitHub. Close only fully satisfied issues, citing evidence; leave partial work
open with specific remaining criteria, including any needed policy decisions.
Keep parent issues and triage labels accurate. Do not auto-close an issue from
a PR unless all acceptance criteria are met.

## Verification And Scheduling

- Each change gets focused synthetic tests and a focused review; browser checks
  are limited to changed journeys using the installed Chromium.
- Run at most two heavyweight browser or test jobs concurrently. Research,
  issue review and lightweight work can run alongside them.
- Integrate continuously and run the full synthetic suite once on the combined
  result. After a failure, rerun affected tests; repeat the full suite only if
  the scope of a fix warrants it.
- Check formatting on changed files, then once on the combined result. Run a
  synthetic benchmark once on the combined result where feasible; report its
  scope and limitations without claiming unmeasured performance gains.
- Record existing evidence rather than repeating earlier full suites. Publish
  smaller ready groups and report blockers or long-running work promptly.

Final reporting must distinguish merged code, unpublished changes, research,
issue changes, test results and any unfinished or unverified requirements.
