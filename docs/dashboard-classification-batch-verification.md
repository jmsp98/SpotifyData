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
their reasons. The result does not cover later additions or the later combined
browser run.

## Browser journeys

The initial browser journeys ran individually and sequentially in draft
worktrees, with synthetic or mocked inputs:

| Journey | Branch commit | Result |
| --- | --- | --- |
| Discovery | `1e4c8c4254ab659c1ea2b3710c66f503d0ca4ed5` | 4 passed |
| Comparisons | `5d39fb230d605eb33d860f2f43a035b37c4cdf84` | 2 passed |
| Artwork | `c4b1b81e9717c8fd64fa29c10ebc4b0c2aa1dc42` | 2 passed |

These are separate branch-level journeys. A later combined browser run on
integration commit `a327437abcfd3600dfdd1fe4fb8160f65bde2b41` reported
**10 passed**, using synthetic data and a mocked provider:

```sh
RUN_BROWSER_TESTS=1 PYTHONDONTWRITEBYTECODE=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 /Users/jackpalmer/Repos/SpotifyData/.venv/bin/python -m pytest -p no:cacheprovider -v tests/browser/test_discovery_journey.py tests/browser/test_discovery_outcomes_journey.py tests/browser/test_year_comparison_journey.py tests/browser/test_period_artwork_journey.py
```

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

The subsequent benchmark commit `9c575c234b271c1532bd237a5a5dffcdf529c707`
was merged at integration HEAD `71eaa849e72372e74507beba3439b64e12a365d6`
after the combined non-browser run. Focused tests reported **33 passed**,
including Chromium smoke tests. This benchmark commit is not covered by the
combined full suite or the combined 10-journey browser run.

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
