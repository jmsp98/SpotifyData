# Batch 4 synthetic verification

This record describes reported local synthetic verification, not CI results or a
release approval. The independent changes were combined for verification; this
record does not imply that they have been merged into main.

## Combined revision

The combined base was `51cf59b845a1cf7833b7772a7f73aa8ccb94a7e0`.
Integration commit `8ec9eada49006c2b8b66220435dd107c8fd91198` included:

| Work | Commit |
| --- | --- |
| Artwork disclosures | `7f22fed2ce7cf0106cebf96d7ff407d6741bb7b6` |
| Overview | `2a406f1799caf029d699580aa90a294c9324eed3` |
| Identity | `5ff87b775285b0b92f99158098bce4b1e3def629` |
| Catalogue | `ba726fa1ee156d264df25647d40b9bb24946da70` |
| Coverage | `b093f7ace45bf9d8b8e39f9e6f1d332df7b450c6` |

At `8ec9eada49006c2b8b66220435dd107c8fd91198`, the reported run of
`RUN_BROWSER_TESTS=0 uv run pytest` produced 1087 passed, 91 skipped, and two
timezone warnings. Browser tests were disabled for that run.

## Identity follow-up

Identity follow-up `96c740614b20954b3421813980509d4e61865e1a` was integrated
on top of the combined revision at
`ec893bba6126db8875f4ad72818ffb0c8160f2c3`. The reported follow-up verification
passed 18 affected tests. The full suite was not run at this later integration
commit; the full-suite result above applies to `8ec9eada49006c2b8b66220435dd107c8fd91198`
only.

## Limits

- The expanded browser benchmark remained unpublished. Its synthetic smoke
  failed at the custom date lookup, so no timings were produced.
- The artwork period feature was not restored. The artwork change consists of
  disclosures only, and the browser artwork disclosure lacks a focused journey.
- Real data was not accessed for this verification.
