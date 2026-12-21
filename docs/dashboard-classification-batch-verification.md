# Dashboard and classification batch verification

This is a record of reported synthetic and mocked test evidence, not a claim
about production behaviour or real listening data. The test runs below were not
rerun for this document. The integration commits are separate from this
documentation branch.

## Combined non-browser run

The combined non-browser suite reported **1023 passed, 2 skipped** at
integration commit `1cb9935942ac27a78d345bb1cd8a8f352e429427`. That integration
included these PR branch commits:

| Work | Commit |
| --- | --- |
| Discovery | `1e4c8c4254ab659c1ea2b3710c66f503d0ca4ed5` |
| Comparisons | `5d39fb230d605eb33d860f2f43a035b37c4cdf84` |
| Artwork | `c4b1b81e9717c8fd64fa29c10ebc4b0c2aa1dc42` |
| Classification | `3ef9cc0909bc42337ef9c56a099a181522d723da` |
| Identity | `acf0ced835871ffe854c69c6e323f4b14e382e52` |
| Corrections | `b24351f6e618d509f25683f0baf0cce25ba81942` |
| Catalogue | `25e857f131008d37054ae8a8daad2b771065dd69` |

The two skips are part of the reported result; this record does not identify
their reasons. The result does not cover later additions or a combined browser
check.

## Browser journeys

The initial browser journeys ran individually and sequentially in draft
worktrees, with synthetic or mocked inputs:

| Journey | Branch commit | Result |
| --- | --- | --- |
| Discovery | `1e4c8c4254ab659c1ea2b3710c66f503d0ca4ed5` | 4 passed |
| Comparisons | `5d39fb230d605eb33d860f2f43a035b37c4cdf84` | 2 passed |
| Artwork | `c4b1b81e9717c8fd64fa29c10ebc4b0c2aa1dc42` | 2 passed |

These are separate branch-level journeys, not evidence that the combined
integration was checked in a browser.

## Later additions

The following additions came after the combined non-browser run and were
included in the later integration commit
`a327437abcfd3600dfdd1fe4fb8160f65bde2b41`:

| Work | Commit | Reported evidence |
| --- | --- | --- |
| Benchmark | `86acd463828177f377516359e34185cfc1b5bb39` | 18 focused tests passed |
| Discovery pagination | `622c13f2585542f242a7fb7016c162825cd4c2b2` | Test-only addition; 2 browser cases passed |
| Release classification | `ce4b3fb8bd43d896446b447cf594196ed7ed660e` | 123 focused tests passed on integration `a327437abcfd3600dfdd1fe4fb8160f65bde2b41` |

The discovery pagination cases exercised desktop and mobile Chromium using
synthetic artists and blocked external traffic. The later integration and its
focused results do not extend the earlier 1023-passed full-suite result.

The latest benchmark browser commit,
`87fd167cadbe3021986b2d0542aed55814f07c31`, is **not included** in either
integration commit above or the combined non-browser run. Its browser campaign
is separate evidence and must not be attributed to those integrations.

## Remaining limits

- Artwork work is partial: the pre-download launcher remains limited to
  all-time top artists; a yearly launcher, album artwork expansion and automatic
  custom-range requests are not included.
- Artwork requests already authorised or in flight may continue after a period
  change, expiry or revocation; an image already delivered to the browser may
  remain visible until a later update. Offline failures leave placeholders.
- The benchmark's frozen catalogue measurements are server-side synthetic
  observations, not end-to-end browser latency. Selected startup phases exclude
  imports, process launch, server binding and rendering. Five samples and
  uncontrolled machine activity do not establish tail latency, firm targets or
  causes; the synthetic catalogue lacks eligible five-track albums,
  classifications and artwork.
- The separate later browser benchmark covers only bounded synthetic Home and
  Library journeys. It uses mobile viewports on a desktop, not physical mobile
  devices; browser memory and many interactions remain unmeasured. Three
  samples, blocked external resources and uncontrolled load limit interpretation.
- The release classification work is an isolated synthetic prototype, not a
  production integration or real-world evaluation. Its provisional labels are
  not approved for statistics.

This record does not automatically close any issues.
