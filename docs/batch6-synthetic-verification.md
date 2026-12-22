# Batch 6 synthetic verification record

## Integration scope

The earlier synthetic integration commit was `f26e179e6bb82291f2cc52f65b0d1fba8412ef34`, based on `main` at `5a7fd7e`. Its history combines these branch heads:

| Work | Head |
| --- | --- |
| Plan | `0205bb2` |
| Preview ([PR #167](https://github.com/jmsp98/SpotifyData/pull/167)) | `c30f771` |
| Identity | `045b994` |
| Classification | `c50ade3` |
| Performance | `434a486` |
| Dashboard | `ef00b7c` |
| Catalogue | `5caca11` |
| Evaluation | `bad65a6` |
| Library | `010f013` |

The later integration commit `4e652c231e2b8383a394b2725e72acc3274a5984` includes that earlier integration and these published PR heads:

| Work | Head |
| --- | --- |
| Lookup trace ([PR #179](https://github.com/jmsp98/SpotifyData/pull/179)) | `23b1191` |
| Verification record ([PR #178](https://github.com/jmsp98/SpotifyData/pull/178)) | `59b307c` |
| Classification accuracy ([PR #176](https://github.com/jmsp98/SpotifyData/pull/176)) | `a048eede` |

This subsequent record update is not included in `4e652c2`. The PR heads above were combined in that integration; this does not mean the PRs were merged into `main`.

## Test evidence

- At `f26e179`, the reported full integration run, `RUN_BROWSER_TESTS=0 uv run pytest`, had **1,286 passed, 97 skipped**, with two timezone warnings. Browser tests were disabled in that run; it was not a full-suite result for `4e652c2`.
- Focused #179 tests reported **23 passed** with browser extras installed. An initial run without Playwright had **4 failed**; the subsequent run passed after the dependency was available. These were non-browser tests.
- At `4e652c2`, focused #176 tests reported **19 passed**.

These runs used synthetic data, not personal data.

## Integrated browser evidence

At `f26e179e6bb82291f2cc52f65b0d1fba8412ef34`, a separate browser run reported **30 passed** across preview, Library, Overview and song loyalty journeys on desktop and mobile. It used synthetic fixtures, mocked or disabled providers, and external request blocking, including blocked stylesheets. No real data was used.

```sh
RUN_BROWSER_TESTS=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 PYTHONDONTWRITEBYTECODE=1 PLAYWRIGHT_BROWSERS_PATH="/Users/jackpalmer/Library/Caches/ms-playwright" /Users/jackpalmer/Repos/SpotifyData/.venv/bin/python -m pytest -p no:cacheprovider -v tests/browser/test_period_artwork_preview_journey.py tests/browser/test_library_journey.py tests/browser/test_journeys.py::test_overview_period_and_details_survive_navigation tests/browser/test_song_loyalty_journey.py
```

## Independent browser evidence

These are separate runs from the integrated browser run above. They used synthetic data and mocks, with external CDN stylesheets blocked; no real data was used.

- Preview: **2 passed** across desktop and mobile at final head `c30f771`, after the formatting-only commit hook. An earlier run also reported **2 passed** before the hook; see [PR #167](https://github.com/jmsp98/SpotifyData/pull/167).
- Library: **22 passed** across desktop and mobile in a standalone run at `010f013`. An earlier pre-commit run also reported **22 passed**; [PR #177](https://github.com/jmsp98/SpotifyData/pull/177) describes that earlier run as preceding a final copy-only edit.
- Dashboard: **9 passed** in synthetic desktop/mobile browser and delayed-detail checks at `ef00b7c`; see [PR #174](https://github.com/jmsp98/SpotifyData/pull/174).

## Observations and limits

- The catalogue experiment documented in [PR #175](https://github.com/jmsp98/SpotifyData/pull/175) reported three trials across five strategies, with 1,000 generated records per source. Monitoring affected the measurements, and the small synthetic workload is not representative. Sampled checks and disk peaks are not hard resource limits; no production architecture or real-catalogue feasibility conclusion follows.
- The cause of the Lookup browser observations remains unresolved; [PR #173](https://github.com/jmsp98/SpotifyData/pull/173) documents a bounded synthetic investigation, not a confirmed diagnosis.
- The artwork service prototype is uncommitted and excluded from the integration. The parent reported mock regression tests reproducing a remembered-consent result-publication versus revocation race in the modified service worktree: **3 failed, 1 passed**. The status on original `main` was not independently verified. No actual provider or personal data was used. The earlier full suite did not test this excluded prototype.
- The trace work was subsequently published as #179 and included in `4e652c2`. The parent reported that the first trace failed handoff correlation and a corrected trace succeeded. In one synthetic, cold, 1,000-record desktop run, the reported heading wait was **0.278 s**, the `artist_wait_s` text-containment wait on the entire `#lookup-content` element was **5.841 s**, and end-to-end time was **6.190 s**. This text check does not measure artist visibility. Phase timings are observational and do not establish a cause; event delivery can lag actual browser events. Two CDN requests were blocked, and no real data was used.
- A second reported synthetic, cold, 1,000-record desktop run with an instrumented DOM probe returned success in **6.423 s**. Its pre-assertion probe took **6.062 s**, compared with the first trace's **5.841 s** text-containment wait. The probe shifts where time is observed; these separate runs are not a controlled comparison and establish no root cause. CDN requests were blocked, and no real data was used.
- This record does not claim a provider UI, a real-data performance baseline, or hard resource limits.

The results above are reported evidence, not new runs performed for this documentation record. The service regression and trace run outputs were not independently available for this record.
