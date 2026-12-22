# Batch 5 synthetic verification record

## Integration scope

The synthetic integration commit was `09df1ef4a2628b0b2c8ac2fb6f64a0663361a5a9`, based on `main` at `5e258ae`. Its history includes the following exact branch tips:

| Work | Commit |
| --- | --- |
| Plan | `71f7c3a` |
| Catalogue | `617c71d` |
| Identity | `830c3ec` |
| Classification | `7d16a71` |
| Concentration | `cad603a` |
| Bench | `22a9b88` |
| Artwork | `03fcd23` |
| Coverage | `c9b0ec9` |

The plan was the first-parent starting point; the other tips were merged into the integration history. Later commits are not included in the verification at `09df1ef`.

The full integration run, `RUN_BROWSER_TESTS=0 uv run pytest`, reported **1163 passed, 93 skipped**, with two timezone warnings. Browser tests were disabled for that run.

The documentation-only follow-up `0ab1e7b` for [PR #163](https://github.com/jmsp98/SpotifyData/pull/163) was not part of this full suite.

## Later integration

Overview was published as [PR #169](https://github.com/jmsp98/SpotifyData/pull/169), with head `54758c6891ed9cf8ff26e7100876cb5b82ac7696`. It was integrated with the identity documentation follow-up `0ab1e7b` in `de14118b97564af88c6318eb533768e87a62a741`. At `de14118`, affected Overview-related tests reported **122 passed, 2 skipped**. No full suite was run on that later revision, and no test assertions were changed.

## Browser evidence

- A separate combined browser run on integration commit `09df1ef4a2628b0b2c8ac2fb6f64a0663361a5a9` reported **14 passed** using synthetic data across desktop and mobile, with a mocked service and external stylesheets blocked. Initial setup failed because Playwright was missing; the subsequent run succeeded using a cached package.
- On the artwork branch, two artwork preview browser tests passed across desktop and mobile before a formatting-only hook. No real providers were used. This is separate from the full integration run.
- Before publication, Overview browser tests in an unpublished worktree reported **6 passed**, with a further **2 passed** for delayed responses. These results were not part of the full integration run above.

## Independent synthetic campaign

The independent 10,000-record synthetic campaign reported **28/28 successes**, with one repeat. Chromium blocked two CDN assets per run, and Lookup timings showed mixed variation. No real data was used. The result is exploratory and does not establish performance variance or a bottleneck. [PR #166](https://github.com/jmsp98/SpotifyData/pull/166) contains the campaign details and limitations.

## Boundaries

This record does not claim complete classification, completed artwork requests, or completion of [#68](https://github.com/jmsp98/SpotifyData/issues/68) or [#72](https://github.com/jmsp98/SpotifyData/issues/72). The original worktree's staged files were left untouched.
