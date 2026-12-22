# Dashboard music intelligence: next batch plan

## Baseline and authorisation

- Base all eight independent workstreams on `main` at `5e258ae` (`5e258ae9dae3cd42de42a7c51c6f1f71436931a4`). This is a plan, not authorisation to merge or to claim the linked issues complete.
- Existing draft PR #158 is an independent synthetic-first coverage adapter, not production classification. Review its current head and evidence before deciding whether to merge it or build on it. Workstream E must coordinate with it rather than silently assuming it is on `main`; publish E independently, with any dependency made explicit.
- Use synthetic or mocked inputs only. No personal listening history, local dumps, API responses, or third-party network access for investigation, tests, benchmarks or implementation without separate, specific user approval. GitHub operations for the approved workflow are authorised; this is not permission to contact music-data providers. Never commit or publish personal data, mappings, tokens, dumps or sensitive derived output.
- Leave staged user files and all old worktrees untouched. Do not remove, reset, clean or repurpose them. Create one new worktree and branch per workstream, checking parent, target path and branch first. Preserve existing artefacts and avoid destructive resource use.

## Independent workstreams

### A. Artist concentration and loyalty (#22)

Deliver a clearly defined artist concentration measure alongside existing repeat measures. Preserve the established artist credit and play/time metric policies: skips are not plays, play counts and listening time remain distinct, and the selected global period and empty results are respected. Define the numerator and denominator for each displayed share; ensure each share is bounded between zero and one even where artist credits overlap. Do not add credited-artist totals as though they were distinct listening events. Test synthetic collaborations, ties, thresholds, zero denominators and period changes without silently changing attribution.

### B. Independent dashboard performance (#68, #72)

Measure synthetic server and real-browser scenarios independently, including startup, tab changes, Lookup, date selection, ranking and representative search/browse beyond the top ten. Record cold and warm cache state, synthetic size, sample count, machine, method, elapsed time and relevant memory. Isolate each scenario so one failure or timeout does not suppress later results; report every scenario's success, failure, timeout or unavailable measurement with its reason. Preserve period, measure, album identity and existing browsing semantics. Recommend changes or targets only from measured evidence; do not claim a production or personal-history benchmark.

### C. Insight-led Overview

Implement the user-approved insight-led Overview, with compact statistics and useful insights derived from actual available data. Preserve existing controls and their behaviour, including global period and other current selection, navigation and accessibility controls. Do not fabricate insights or imply confidence unsupported by the data; show an honest empty or insufficient-data state. Verify desktop and mobile layouts and synthetic control, period and empty-state behaviour. Any new insight definition must make its measure and scope understandable.

### D. Artwork preview and scoped consent

Provide a safe local preview before any request, followed by explicit, service-level consent scoped to the exact names and purpose being submitted. A hard privacy gate at the service boundary must deny unauthorised requests even if UI state, callbacks or callers are bypassed. Test expiry, revocation, period changes, concurrent submissions and queued/in-flight requests with mocks; accurately communicate what can and cannot be cancelled. Fail closed and retain placeholders when permission is absent. Do not reapply reverted #143; inspect the current implementation and its history, and design and test a fresh solution around its failure modes. No real provider requests are authorised.

### E. Coverage semantics and evaluation (#158)

Coordinate with draft #158 and keep the work synthetic. Split direct evidence into unambiguous and ambiguous labelled states; distinguish artist estimates from direct labels and explicitly represent missing, unsupported and unclassified states for genre and style independently. State precedence and whether an estimate coexists with ambiguous evidence rather than treating an estimate as verified classification.

Define the eligible song population and stable song identity before reporting any percentages. For each label, its song denominator is the number of distinct eligible songs in the selected scope, not the number of labels, releases, rows or credits; its numerator is distinct eligible songs receiving that label. A multi-label song contributes once to each applicable label, so label numerators overlap and their percentages must not be summed as a partition. Report mutually exclusive evidence-state counts separately, with their own explicitly defined eligible-song denominator, and specify how missing identity and missing album information affect inclusion. For play share, divide eligible labelled plays by all eligible plays; for listening-time share, divide eligible labelled listening time by all eligible listening time. Apply the existing skip/time policy to unexpanded listening events and count each event or its duration at most once per label; labels can still overlap. Test ambiguous labels, multiple labels, estimates, missing genre versus style, missing album, repeated events, zero denominators and overlapping percentages.

### F. Bounded catalogue strategy comparison (#56)

Compare history-targeted song, personal artist and feasible hybrid/full strategies on a common reproducible synthetic corpus and comparable queries. Specify resource caps, dataset shape and completeness, machine and settings; measure initial build, incremental refresh, lookup, elapsed time, memory, peak disk including temporary files, interruption recovery and safe publication. Include single-stream compression trade-offs where simulated and identify what synthetic results cannot establish. Preserve prior artefacts, recommend a bounded next decision with uncertainties, and do not build a full production index or extrapolate synthetic/partial runs as full-dump measurements.

### G. Local identity and decisions (#57, #58)

Develop stable local recording and artist identity and reversible confirmed/rejected decisions that survive refresh and can be inspected with their evidence. Preserve privacy; never encode personal confirmations as universal truth. Handle namesakes, aliases, collaborations, credits, identifiers, editions, remixes and other version conflicts without equating names or transferring labels across unverified recordings. Specify what happens when source evidence or rules change: retain the user's decision and provenance, flag changed or conflicting evidence for review, and do not silently overwrite it or assume it remains universally valid. Test synthetic collisions, false positives, refresh, reversal and evidence changes; coordinate the persistence contract with future catalogue and correction work.

### H. Synthetic end-to-end classification (#60, #61)

Exercise release-evidence classification and separately labelled artist estimates end to end using synthetic inputs only. Preserve genre/style separation, provenance, uncertainty, compilation fallback, alternatives, corrections and abstention; prevent duplicate editions dominating evidence and prevent estimates feeding back as verified evidence. Use held-out target recordings and related editions for synthetic evaluation and report sample sizes, precision, coverage, limitations and distortion where measurable. Test version conflicts, namesakes, collaborations and insufficient evidence. This demonstrates synthetic behaviour only, not production accuracy, coverage, source suitability or readiness, and does not by itself satisfy the issues' full evaluation criteria.

## Coordination and delivery

- Eight independent worktrees and branches, A through H; publish each independently as a scoped draft PR against `main`. No PR quota or obligation to split or combine work merely to reach a count. Record exact base, head, scope, dependencies and test evidence in each PR; do not use closing keywords for partially addressed issues.
- Assign a single owner before editing any shared file. In particular, coordinate C/D for Overview and artwork UI, E/H for classification/evaluation contracts, F/G/H for catalogue and identity interfaces, and B with any shared browser harness or dashboard controls. Prefer separate modules and tests; if a shared edit is unavoidable, agree the interface and owner first and integrate explicitly. Do not overwrite another stream's work.
- Run focused synthetic/mocked tests for each stream, including its failure and privacy cases. Limit browser or other heavy jobs to at most two concurrently across all worktrees; schedule resource-intensive benchmarks rather than competing for measurements. Report failures and skips, not just passing totals.
- After the independent heads are ready for integration, run one combined full synthetic regression on an explicitly recorded integration commit containing the exact heads under review; report the SHA, commands, results, skips and any later head changes that invalidate that evidence. Integration is for verification, not permission to merge.
- Review every PR, its privacy boundaries, issue criteria, diff and evidence before marking it ready. The user decides and performs all merges. Do not merge automatically. Do not close an issue unless all of its acceptance criteria are actually proven; partial synthetic evidence must remain labelled partial.

## Production gates

- #59 requires an evidence-based #56 feasibility decision, measured resource limits, source licensing and attribution, safe publication/recovery, and a working reusable catalogue. Synthetic comparison alone is not that decision.
- #62 requires a usable #59 catalogue, non-blocking launch, honest progress and partial states, incremental/recovery behaviour, correction preservation and measured resource usage. #63 requires supported record-level classification, provenance, separate coverage and estimate controls, correct denominators and robust optional-data behaviour. #64 additionally requires inspectable evidence and reversible local corrections preserved through refresh and recalculation. None is delivered merely by synthetic prototypes.
- Production genre experiences #27, #28 and #29 depend on trustworthy classification, appropriate provenance and coverage, correct listening and multi-label semantics, and usable filtering/drill-down behaviour. Do not claim production readiness, complete these issues, or expose unverified estimates as fact based solely on this batch's synthetic results.
- Any use of actual history, dumps, provider APIs or third-party network, and any production index or production accuracy/coverage claim, requires a separate specific approval and the relevant feasibility, privacy, licensing and evaluation evidence. User approval to plan, commit, push and open draft PRs does not authorise those activities.
