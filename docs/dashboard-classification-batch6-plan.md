# Dashboard and classification: Batch 6 execution plan

## Baseline and authority

- Start from `main` at `5a7fd7e3cf8d226dfc6a19f5333ac793d17d22f8`. This is an approved written execution plan, not evidence that any issue is complete or authority to merge. Recheck issue, PR and base status before implementation.
- Use synthetic fixtures and mocked services only for investigation, development, tests and benchmarks. Do not read project `data/`, real listening history, personal metadata or mappings, actual catalogue files or provider responses. No third-party network or providers; local loopback for the synthetic browser is permitted. GitHub operations for the authorised branch/PR workflow are separate from music-data access.
- Local real-data aggregate evaluation requires separate, explicit user approval covering the data, method, outputs and privacy controls. Nothing here implicitly authorises it. Likewise obtain explicit approval of resource limits before resource-intensive trials or real-data work; propose bounded CPU, memory, disk, duration and concurrency limits, stop conditions and artefact locations first. If approval or safe monitoring is unavailable, stop and report rather than guess. The two-heavy-job ceiling below is not approval for any particular resource budget.
- Never commit or publish personal data, tokens, private mappings, actual catalogue contents or sensitive derived output. Preserve prior artefacts and staged user files. Do not reset, force push, amend, delete worktrees or bypass hooks. Only the user merges.

## Eight parallel streams

Each stream owns a separate branch, worktree, scoped commits and draft PR; publish a ready stream independently rather than waiting for the others. Base each on the recorded main commit unless an explicitly identified dependency requires a later user-merged base. A stream may produce a documented negative result instead of an unsafe change. Issue references below express scope, not automatic closing instructions.

### A. Overview and closeout review (#22, #79)

- Verify current issue criteria against merged code, the exact base and existing tests and evidence. Record what is proved, missing or only prototyped; recommend closeout only if every criterion is met, without closing anything automatically.
- Polish the existing Overview for desktop, mobile and keyboard: visible focus, logical tab order, operable controls, accessible labels, navigation, responsive density and sparse/empty states. Use synthetic browser journeys and assertions, including period changes and navigation.
- Preserve existing repeat, concentration and other metrics, definitions, selected-period semantics, attribution and play-versus-time treatment; do not silently change calculations, remove controls or claim live usability validation. Check ties, skips and empty data against existing behaviour.

### B. Independent performance (#68, coordinated with #72)

- Establish repeatable, independent server and browser baselines on synthetic 10,000- and 100,000-record histories. Measure cold and warm startup, tab changes, Lookup, date selection, rankings and representative Library search/order/page interactions. Run scenarios independently so a timeout or failure cannot hide later results.
- Investigate the approximately 5-6 second all-time song Lookup handoff observed in Batch 5 as a hypothesis, not a proven bottleneck or representative latency. Reproduce the precise action and fixture, separate browser, callback, network-to-loopback and rendering costs where measurable, and profile before selecting a narrow change. Record if it cannot be reproduced.
- For a justified change, run matched before/after trials on the same machine, fixture seed, environment, cache state and scenario; repeat, report individual outcomes and spread, and include unsuccessful or timed-out trials. Record exact revisions, commands, dataset shape, sample counts, warm-up, machine, elapsed time, memory where available and blocked external assets. Avoid unsupported causal or production-performance claims.
- Set a finite trial count and timeouts within separately approved resource limits; run measurements without competing heavy jobs. Report limitations and the highest-evidence next action, not an invented target or quota. Coordinate any dashboard or browser-harness change with the designated owner.

### C. Library search and album policy (#72)

- Exercise existing artist, song and album Library search, ordering and bounded pagination beyond the top ten, including deterministic ties, empty results, selected period, play/time meaning, large synthetic histories, desktop, mobile and keyboard. Fix demonstrated gaps without removing existing rankings or truncating the searchable population silently.
- Preserve `(albumName, artistName)` through search, ordering, page changes and detail handoff; test same-title albums by different artists, ties and page boundaries. Coordinate representative interaction measurements with B.
- Characterise and disclose where the existing five-distinct-observed-track eligibility rule applies, including its selected-period scope and 1/4/5-track boundaries. State the explicit policy for browsing versus ranked views based on current behaviour; if a change is desired, present alternatives and obtain a separate decision first. Do not silently change rankings, aggregation or eligibility.

### D. Local artwork preview and isolated consent (#167, #24)

- PR #167 is open and is not in this base. Review its current head and evidence; either make a clearly declared dependent PR after the user merges it, or build an independent non-overlapping synthetic test/design slice. Do not assume its preview has shipped. Improve preview tie disclosure and mobile/keyboard presentation without changing the selected candidates or implying authorisation.
- Separately design and test temporary exact-artist, purpose, session and selection-scoped consent at the service boundary, isolated from remembered permission. Use fake services and clocks only. Cover absent consent, expiry, one-time reservation, concurrent confirmation, period changes, revocation, queued and in-flight work, shared futures, stale UI and cache boundaries. Deny new unauthorised submissions and document honestly what can and cannot be cancelled or recalled.
- No provider implementation or requests, and no new live fetching. Do not reapply reverted #143; inspect its history and failure modes and prove the isolated boundary with offline tests. Do not imply #24 is complete or that a preview grants permission.

### E. Evaluation fixture and safe tooling (#37)

- Extend independently maintained synthetic fixtures and reports to exercise reproducible listening-weighted and random review samples, direct-match and label precision/recall where measurable, coverage by distinct song, play and listening time, artist-estimate quality and distribution distortion. Define eligible populations, identity, denominators, skip/time semantics and uncertainty; separate genre from style and search failure from source absence.
- Provide local tooling that defaults to synthetic input, uses explicit paths and safe output handling, rejects or refuses accidental real input in automated runs, and neither reads `data/` nor sends data over a network. Test output, missing labels, ambiguous matches, hard negatives, zero denominators and privacy/failure paths. Report counts and sample sizes with limitations, not invented percentages.
- Synthetic accuracy is not real-history accuracy. Any real-history aggregate evaluation requires the separate approval and resource gates above, even if the tool could support it.

### F. Catalogue strategy comparison (#56)

- Compare history-targeted song, artist-targeted and feasible hybrid/full strategies using the same reproducible synthetic catalogue, queries and declared source completeness. Record generator, seed, settings, machine, revisions, build and refresh time, query latency, peak memory and disk including temporary files, interruption/recovery and safe publication. Model single-stream compression costs without claiming to have scanned a real dump.
- Agree explicit resource caps and stop conditions before bounded trials, preserve previous artefacts and report failed or unavailable measurements. Document feasibility, privacy, licensing, recovery and resource gates, uncertainties and a recommendation supported only by the synthetic evidence.
- No real catalogue, full production index or production build without separate explicit approval and a feasibility decision. Synthetic results cannot establish production scale or satisfy those gates alone.

### G. Identity and evidence snapshots (#57, #58)

- Develop narrowly scoped synthetic stable recording/artist identity and inspectable evidence snapshots only where privacy, staleness and retention can be guaranteed. Define stable keys, source/version provenance, refresh and conflict detection, retention/deletion, reversible confirmed/rejected decisions and failure behaviour before persisting anything. If guarantees cannot be made, use ephemeral synthetic fixtures and document the blocker.
- Test namesakes, aliases, identifiers, collaborations, credits, repeated recordings, title collisions, editions and live/remix/acoustic/instrumental conflicts. Names or IDs alone are not proof; do not conflate group and member, transfer labels across unverified recordings, turn personal decisions into universal facts or silently retain stale evidence as current. Coordinate an explicit interface with F and H without exposing personal mappings.

### H. Evidence-bound synthetic classification (#60, #61)

- Exercise synthetic positive cases and hard negatives at observable release and artist-estimate boundaries. Preserve provenance, alternative and conflicting evidence, independent genre/style labels, uncertainty, corrections and abstention. Distinguish direct release evidence from estimates, use compilation evidence only as an explicit fallback and treat a missing compilation tag as unknown.
- Test duplicate editions and release families, versions, shared titles, namesakes, collaborations and unsupported transfers. Do not let duplicates dominate, feed estimates back as verified evidence or invent support thresholds. Withhold targets and related editions for synthetic evaluation; coordinate metrics and fixture contracts with E and identities with G.
- Document sample counts and results only where measurable. No production classification or production accuracy/coverage claim until identity, provenance, privacy, catalogue feasibility, independent evaluation and user-approved thresholds and release gates are satisfied; synthetic tests alone do not satisfy them.

## Ownership and seams

Assign one owner to each shared production file before edits. Prefer separate modules, fixtures and tests; no concurrent edits to the same production file. Any unavoidable shared-file change belongs to one designated integration owner, with interface changes agreed and documented before dependent work proceeds. Do not copy competing changes over each other.

| Seam | Ownership and integration rule |
| --- | --- |
| Overview and preview | A owns `src/dashboard/tabs/overview.py`; D owns isolated preview/consent modules and tests. A or a designated integrator alone wires D's agreed interface after dependency review. |
| Library and Lookup | C owns `src/dashboard/tabs/library.py` and Library tests. B owns benchmark scripts and benchmark-specific fixtures; any Lookup or shared dashboard edit needs a single agreed owner and separate integration. |
| Browser harness | Each stream uses its own journey tests; one designated integrator owns `tests/browser/conftest.py` or other shared harness changes. |
| Evaluation and classification | E owns evaluation fixtures/reporting contracts; H owns separate synthetic classification scenarios. Agree a versioned input/output seam before sharing fixtures or editing common modules. |
| Catalogue and identity | F owns synthetic catalogue comparison tooling; G owns identity/evidence work. Agree a minimal synthetic identity/evidence contract for H; an integrator handles shared persistence or pipeline wiring only after privacy and retention gates pass. |

If a needed interface or policy cannot be agreed without changing another stream, publish the independent evidence and record the dependency instead of forcing integration. Production wiring is not authorised merely by agreeing a seam.

## Delivery and verification

1. Check parent directories and branch/path absence before creating worktrees. Record the base, branch, exact head, scope, dependencies and outstanding decisions for each independently scoped commit and draft PR. Stage only that stream's files; preserve unrelated staged work. Use no automatic closing keywords and do not merge.
2. Run focused synthetic/mocked tests for each stream, including failure, accessibility and privacy cases as relevant. Publish each ready PR independently with commands, exact tested SHA, results, skips and limitations. Do not invent a PR count or completion quota.
3. Allow at most two heavy jobs across all worktrees; run timing-sensitive benchmarks without competing heavy jobs. Bound trials under the separately approved resource limits, stop on a cap or safety failure, and report it. No third-party requests during browser or other tests.
4. Once the intended heads are ready, create an explicitly identified integration revision and run one combined full synthetic regression. Record exact included heads, integration SHA, commands, results, skips and failures. Run focused browser and affected-area reruns as needed, including after any subsequent code or hook change; clearly state which revision each result covers. Do not present an earlier run as proof for later heads.
5. Review each PR and the integration evidence against the actual issue criteria and privacy gates. Report unresolved dependencies, policy decisions and any unverified claims; the user decides whether and when to merge or close issues.
