# Synthetic Lookup handoff phase trace (#68)

This opt-in diagnostic accompanies, but does not change, the existing browser
benchmark. The recorded 5-6 second all-time handoffs in
`dashboard-library-performance-campaign.md` include Playwright actions,
assertions and frames; their cause remains unknown. The coordinator supplied two
synthetic, instrumented observations described below. Further runs require
coordination with the parent.

## Coordinator observation

One corrected trace reported success on a cold application cache with 1,000
synthetic records and desktop viewport. The coordinator supplied the following
sanitised stdout summary (rounded seconds, not the complete raw output):

```text
status: success
handoff request: approximately 0.050-0.053 s
lookup_content request: approximately 0.099-0.157 s
heading wait: 0.278 s
artist text assertion: 5.841 s
repeat heading / artist / stat assertions: approximately 0.003 s each
click to verified: 6.190 s
external CDN resources: blocked
```

The request times are event-delivery timestamps relative to pre-click, not exact
network timings. This is one observation, not a distribution or proof of cause.
The artist check is **not a visibility wait**: the benchmark uses
`expect(page.locator('#lookup-content')).to_contain_text(...)`, which checks the
entire descendant text. The song heading visibility check precedes it; the artist
is rendered as a sibling paragraph in the same profile. A visible heading does
not establish that the text assertion, dynamic rerenders, or Plotly work have
finished. Playwright's assertion defaults to a five-second retry timeout, but
5.841 seconds does not prove a retry or timeout: a successful call may also spend
time in browser-side evaluation, event dispatch, scheduling or rendering.
The repeat waits do not identify which of those occurred earlier. Blocked CDN
styling changes layout, and this result does not represent normal styled browsing.

A second coordinator run with the DOM probe reported approximately 6.062 s in
`probe_before_artist_s`, before the original artist text assertion. The apparent
delay moved into the added instrumentation; this is not evidence of a speed-up,
nor a definitive root cause. The two instrumented runs are not directly
interchangeable, and a single observation of each does not establish variance.

From this worktree, with the existing interpreter, Playwright and Chromium
already installed, run only after the parent approves:

```sh
/Users/jackpalmer/Repos/SpotifyData/.venv/bin/python scripts/trace_lookup_handoff.py --run --size 1000 --scenario lookup --viewport desktop --timeout 120
```

Add `--dom-probe` to enable the optional probe. It does not change assertion
success criteria but can change the observed timing.

Use `--scenario custom_lookup` for the established custom-date setup, or
`--viewport mobile` for a viewport rather than mobile hardware. A run starts one
cold application-cache worker; repeat invocations are independent. It does not
measure a warm application cache. Maximum size is one million generated records
and the subprocess timeout is limited to 300 seconds. A timeout kills the POSIX
worker process group; detached descendants and abrupt orchestrator termination
are not guaranteed to be cleaned up. Temporary-directory cleanup and process
reaping are outside the subprocess timeout. Cleanup failure changes the status
to failure, retains the prior status, and reports `temporary_cleanup_failure`;
synthetic files may remain under `/tmp`. Redirect stdout only to a new,
reviewed location outside `data/` if retaining output; no file is written by
the trace itself. Inspect status and completeness before using any timings.

The runner generates the existing deterministic browser fixture in a fresh
temporary working directory under `/tmp`, uses mocked enrichment and disables artwork. It
reuses the existing loopback-only Python socket patch, Chromium proxy and DNS
restrictions, browser request routing and WebSocket blocking. Two CDN resources
are intentionally blocked; unexpected or missing blocked resources and browser
errors fail the worker. Blocked styles affect layout. These controls are not an
OS sandbox or firewall. Neither the worker guard nor temporary cwd proves that
native code cannot access repository `data/`; run only with a trusted codebase
and installed dependencies. No real history, provider metadata, production
server or network should be supplied. The trace has no input path or remote URL
option. The isolated temporary `data/` belongs solely to the generated fixture.

The output is synthetic and instrumented, not a production performance record.
The `timings` dictionary mixes elapsed durations, request lifecycle observations,
the pending-request count and optional nested DOM-probe observations; its
entries are not uniformly durations and must not be blindly summed.
`actionability_trial_s` is Playwright's trial click before the measured click;
it may scroll or otherwise perturb the journey. `click_s` includes a second
actionability check, dispatch and Playwright's own waiting. The subsequent
heading, artist and selected Total Plays waits, two animation frames and repeated
assertions are separate host-clock durations. `repeat_heading_s`,
`repeat_artist_s` and `repeat_stat_s` break down `repeat_assertions_s` after
the frames; the combined interval also includes minor timing overhead.
`click_to_verified_s` starts just
before listeners are attached, and includes click through the repeated checks;
it is not exactly the original benchmark interval. Frames are opportunities,
not evidence of pixels displayed or visual stability.

With `--dom-probe`, a browser-side 200 ms interval records at most 100 interval
samples and stops at 20 seconds. Three separately reserved manual snapshots
before the click and around the artist assertion remain eligible after either
limit, giving at most 103 samples. `dropped` counts rejected attempts by interval
or manual kind, not intervals that would have occurred after the timer stopped;
`interval_stop` records whether the cap or deadline stopped it, or null if the
probe stopped first. Duplicate or unrecognised manual phases are dropped. A failed
or unexecuted manual evaluation cannot appear in the sample list. Each sample has
browser-monotonic elapsed and inter-sample
gap times, fixed heading/artist presence and approximate visibility booleans,
artist viewport intersection, numeric scroll position and count of running
animations on the profile subtree and ancestors. Visibility is an approximation,
not Playwright's own visibility or an occlusion test; viewport intersection is
not actionability. Timer gaps can indicate main-thread or scheduling delay, but
background throttling, instrumentation and clock scheduling are alternatives.
At the snapshots around the assertion and at the end, separate native
`textContent` reads return only whether the synthetic artist substring occurs,
elapsed time and descendant count. They do not measure Playwright's text
algorithm, normalisation or retries and can themselves add load. Samples may
miss brief DOM changes or end before a long assertion;
instrumentation and synchronous snapshots can perturb the timing being measured.
The probe cannot establish why a thread was blocked or causality from one run.

Dash request entries start when Playwright delivers the request event to the
Python controller, relative to the same pre-click clock. Sync Playwright pumps
events during its API calls: an event can remain queued until a later call, so
the recorded timestamp can lag the actual browser event by the time between
calls or longer. Request-to-response differences can therefore overstate or
understate the actual interval and cannot be treated as exact network timings.
Response means headers,
and finished means request completion, not completion of browser rendering;
durations overlap the click and waits and must not be summed. The handoff
classification requires the exact registered Library callback output key, all
four output properties (including the matching Dash duplicate-output suffixes
when present), and the synthetic Library song trigger. The prior classifier
required unsuffixed properties, whereas Dash's renderer can send duplicate-output
hash suffixes. That is a likely explanation for the coordinator's `handoff_missing`
result, not proof of the particular request observed: its payload was not retained.
The separate `lookup_content` request is not the handoff. It identifies the
profile callback output, with all other
Dash requests counted as `other_dash` or `unclassified_dash`. Multiple,
missing, failed or unfinished handoff requests fail the run. `pending_requests`
is a snapshot after the final assertion, not a network-idle guarantee. Other
callbacks may continue after capture ends. The instrumentation adds overhead
and uses event-delivery times, not server execution or browser performance clock
timestamps; it cannot by itself assign server versus transport time.

Output retains timing categories, HTTP status, counts, synthetic sample sizes,
browser version and configuration only; it omits DOM names, request bodies,
URLs, browser errors and worker stderr. `failure_categories` uses fixed labels
for scenario, browser, blocked-request and handoff failures; worker-level errors
are intentionally coarse and do not include exception text.
It does not capture screenshots, HAR files, profiles, or traces. Never adapt this
runner to real history: even temporary browser state and generated application
cache are not a privacy sandbox. Record source revision, exact command, runtime,
environment and machine conditions separately. Small fixtures and a single run
cannot establish a bottleneck, reproducibility, production behaviour or tail
latency; compare with the original benchmark and investigate before optimising.
