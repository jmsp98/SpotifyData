# Finish And Classification: Parallel Plan

Status: implementation batch, not a promise to close every linked issue. All
feature work begins from current `main` or updates its existing draft branch.
Use separate worktrees, independent PRs and explicit file ownership. Do not
remove old worktrees or alter unrelated changes without permission.

## Objectives

Finish incomplete dashboard work and assess a cautious path towards a local
classification system. Correct the issue tracker against merged evidence.
Do not silently change existing rankings, credit attribution, time zones,
listening definitions or records. Album identity is `(albumName, artistName)`.
First observations are from imported history, not first-ever listening. Do not
claim an observed period is complete merely because timestamps bound it.

## Workstreams

| Workstream | Scope and issue | Ownership and dependencies |
| --- | --- | --- |
| Discovery | Finish #81 and draft PR #132: follow-up states, definitions, bounded results and measured performance. | Existing discovery branch; owns discovery analytics and Artists additions. |
| Comparisons | Finish #82 and draft PR #133: comparable observed ranks, totals, labels and efficient selection. Explicitly disclose incomplete history and incomparable periods. | Existing comparisons branch; owns comparison module and its year panel. |
| Artwork | Advance #24 with opt-in, offline-safe artwork in selected year and custom views. Send only names needed for visible/preset content; do not broaden consent silently. | Independent branch; artwork service and UI, coordinate shared app edits. |
| Overview evaluation | Evaluate #79 synthetic prototype on desktop, mobile and keyboard; record limitations and design decision. | Independent documentation branch; no production redesign without approval. |
| Loyalty coverage | Address #22 tied-artist acceptance and #80 illustrative song, duration distinction and browser gap. | Independent branch; loyalty/tests, coordinate artist test ownership. |
| Year-control accessibility | Verify and correct selected-state accessibility for #23 using accessible browser interaction. | Independent branch; shared year controls and targeted tests. |
| Browser and album performance | Assess #68/#72 interactions and album-run cost at representative synthetic sizes; optimise only with evidence. | Independent branch; performance harness and album run changes if necessary. |
| Classification evaluation | Implement bounded, reproducible synthetic coverage/accuracy tooling for #37; clearly distinguish synthetic and real evaluation. | Independent module and tests; no personal history leaves the machine. |
| Recording and artist identity | Prototype conservative matching foundations for #57/#58 with ambiguity and evidence retained. | Independent module and synthetic tests; no automatic changes to existing credits. |
| Catalogue feasibility | Measure a resource-bounded synthetic local catalogue prototype for #56/#59, including safe staging and recovery. | Independent prototype and tests; no production catalogue or unrestricted downloads. |
| Issue audit | Reopen #24 if still incorrectly closed; close fully met research/feature issues with evidence; update partial issues, blockers, parent progress and labels where justified. | GitHub-only, coordinate with feature results. |
| Integration | Review all branches and run combined regression once after ready changes are assembled. | Separate integration worktree; preserve per-PR independence. |

The classification tracks are deliberately limited to independently testable
foundations. Full classification, correction workflows and genre views depend on
measured accuracy, resource feasibility and explicit product decisions. A
synthetic prototype must not be presented as production-ready or as a real
catalogue evaluation. Do not publish private histories or metadata responses.

## Sequencing And Verification

- Start independent streams together; do not wait on a long-running experiment.
- At most two heavyweight browser or test jobs run at once; use installed
  Chromium, synthetic data and mocked network access.
- Each branch receives relevant focused tests, changed-file formatting checks,
  and a focused review. Documentation-only work does not run the application
  suite. Avoid running unrelated suites per branch.
- Assemble non-conflicting ready changes once and run the complete synthetic
  regression suite once. Rerun affected tests after fixes, not the whole suite
  by default. Record exactly which changes were in the combined run.
- Publish independent PRs as they become ready; keep incomplete work as drafts,
  never auto-close an issue unless all acceptance criteria are met.
- Capture benchmark sizes, repetitions, environment and browser/server scope.
  Report regressions and unmeasured areas rather than promising speedups.

## Decisions To Preserve

Keep opt-in consent granular and honest; changing provider disclosures or
sending additional history needs explicit user consent. Keep production
attribution, daily timezone and skip policy unchanged. For ranks, distinguish
the observable imported-history ranking from lifetime truth and withhold
movement when inputs are not comparable. Record unresolved product decisions
instead of choosing an irreversible identity or classification policy.
