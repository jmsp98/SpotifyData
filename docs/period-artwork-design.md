# Period artwork: proposed consent boundary

Status: local preview only. On Overview, the collapsed period artwork preview
lists up to ten artists for the selected year or custom UTC dates. It uses the
same credited-artist play ranking as Overview: play-count ties are ordered by
case-sensitive artist name, so ties at the ten-artist cutoff may be omitted. It
does not consult the artwork service, its cache or either consent state. It is
not a request or a grant, and selected-period artwork is unavailable. The
existing dashboard and launcher remain limited to the all-time top 10 artists.

The preview is recomputed from the selected inputs when expanded. It is only an
informational display: asynchronous browser updates may temporarily show an
older selection, so it must not be used as evidence of authorisation. It includes
credited artists and shows inclusive UTC record-end dates. An empty or invalid
selection does not fall back to all-time names.

A useful first slice would let someone on Overview preview, locally, at most
ten top artists for one selected year or custom UTC date range. Show the period
and exact names, explain that TheAudioDB receives those names and the user's IP
address, and require a separate confirmation before submitting them. No requests
are made merely by selecting a period or displaying a preview. This one-off
authorisation must not enable, depend on, or broaden the remembered all-time
permission. A previously remembered permission is not confirmation for a new
period. The one-off permission must not survive restart or permit other names,
periods or albums. Show placeholders on misses or offline failures and attribute
and link to TheAudioDB when displaying artwork.

Before any network feature is introduced, confirmation must create a
server-owned, single-use grant bound to the exact preview, browser session,
selection and expiry. The service must enforce that
grant for each permitted artist, including cache access, queue admission, each
network request and cache writes. It must not be possible to manufacture or
extend the grant by changing client state. The all-time consent bit and cache
preference must remain unchanged. Expired cache entries must not be displayed
indefinitely by retaining completed futures in the dashboard.

Selection changes, leaving the view, closing the section, expiry and revocation
should invalidate the relevant grant and cancel its queued work. Revocation must
also invalidate running grants before deleting the cache, including on failure.
Future ownership needs explicit handling: the existing service deduplicates by
returning a shared future, so cancelling it could affect the all-time gallery,
while cancelling only a dashboard placeholder leaves the provider request queued.
Separate grant-owned work or reference-counted authorisations are possible, but
either must ensure that no request continues solely on a cancelled grant and
that another independently authorised consumer is not disrupted. Expiry needs an
active cancellation mechanism, not only a check when the browser next polls.

No network operation can be recalled after it starts. Even a final check before
opening a connection leaves a small scheduling gap: an already authorised
request may start or finish after a change or revocation. A response already
delivered to the browser may remain visible until the interface updates. These
limitations must be disclosed rather than described as instant cancellation.

## Blocking decisions and verification

- Define and verify ordering between browser selection changes and confirmation
  requests. Server receipt order is not necessarily the order of user actions;
  an old confirmation can arrive before the change is observed. Browser-side
  revisioning alone is not proof of a server-side ordering guarantee.
- Define per-session ownership, cleanup and concurrent-client behaviour, including
  closing a tab without a final callback, replayed confirmation, slow cache I/O,
  concurrent revocation, service shutdown and failed consent recovery.
- Specify queue deduplication and cancellation at the service boundary, including
  a lookup already waiting for the pacing slot and the second image request.
  Confirm cache reuse and expiry do not leak an authorisation across grants.
- Test those boundaries with synthetic histories, controlled clocks and blocked
  mock services, including both remembered-consent states. No real network or
  listening history is needed. Browser ordering still needs an integration
  assessment before release.
- The current `ArtworkService._submit` requires remembered consent even for
  cache reads, deduplicates by returning shared futures and queues work against a
  global generation. It has no per-session or per-selection grant, independent
  cancellation, or active grant expiry. Reusing `fetch_artist` or cancelling a
  returned future cannot satisfy the one-off boundary. A service-level design and
  implementation must address these together before the preview can submit.
- Show cache retention, reuse and deletion details before confirmation; disclose
  that an already authorised request may start or finish after cancellation,
  cannot be recalled, and images already sent to a browser may remain visible.
  This disclosure does not itself solve the ordering or cancellation problems.

The reverted PR #143 did not cancel its shared service futures on preview
invalidation and required remembered consent. The uncommitted yearly launcher
experiment also enables remembered permission when confirming a year. Neither
implements the separation described here; neither should be reapplied unchanged.
