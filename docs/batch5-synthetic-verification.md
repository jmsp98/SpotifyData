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

The plan was the first-parent starting point; the other tips were merged into the integration history. Later commits are not included in this verification scope.

The full integration run, `RUN_BROWSER_TESTS=0 uv run pytest`, reported **1163 passed, 93 skipped**, with two timezone warnings. Browser tests were disabled for that run.

## Separate browser evidence

- On the artwork branch, two artwork preview browser tests passed across desktop and mobile before a formatting-only hook. No real providers were used. This is separate from the full integration run.
- Overview browser tests on unpublished changes reported **6 passed**. Those changes and results were not part of the full integration run above.

## Independent synthetic campaign

The independent 10,000-record synthetic campaign reported **28/28 successes**, with one repeat. Chromium blocked two CDN assets per run, and Lookup timings showed mixed variation. No real data was used. The result is exploratory and does not establish performance variance or a bottleneck. [PR #166](https://github.com/jmsp98/SpotifyData/pull/166) contains the campaign details and limitations.

## Boundaries

This record does not claim complete classification, completed artwork requests, or completion of [#68](https://github.com/jmsp98/SpotifyData/issues/68) or [#72](https://github.com/jmsp98/SpotifyData/issues/72). The original worktree's staged files were left untouched.
