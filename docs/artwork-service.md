# Artwork service

`src.artwork.ArtworkService` powers optional artist artwork in the dashboard.
Double-click `predownload-artwork.command` to pre-download
artwork for those artists, or to turn permission off and delete the cache. It
explains the data sent to TheAudioDB and asks for permission before reading
history or making requests. The command
reuses cached results, reports progress without printing artist names and uses the
same pacing as the dashboard. It does not pre-download yearly or rolling rankings,
albums or custom ranges.

In Overview, expanding Optional artist artwork also offers a separate preview of
the top 10 artists for a selected year or custom date range. The preview is local
and lists exactly the names that may be sent. Existing all-time permission is
required, but does not itself authorise these extra requests: the user must select
"Send these artist names and load artwork" for each preview. Permission for a
preview is held only in memory and is not remembered across dashboard restarts.
Previews expire after at most five minutes, or sooner if a cached lookup expires;
the dashboard drops its preview and future references even without browser polling,
and cancels its own unresolved submission placeholders. Service lookup futures can
be shared with other previews or the all-time gallery, so invalidating one preview
does not cancel those futures, even when their work has not started.
Refreshing an expired preview requires a new preview and confirmation. A request
already authorised may continue in the service after the preview expires, subject
to the existing queue, revocation and cache rules. An image already delivered to
a browser can remain visible until its next update or the page closes.
Previews are bound to a signed browser-session cookie; tabs and windows sharing that
cookie share a session and can invalidate one another's previews. This is not
authentication against local programs or
untrusted clients on an explicitly exposed dashboard. A dashboard restart
invalidates existing session cookies; reload the page to establish a new session.
Changing period, closing
the section or leaving Overview normally requires another preview and confirmation;
turning artwork off invalidates previews even if permission is later re-enabled.
Only one confirmation may submit each preview. Once the server observes a period
change, closure, expiry or revocation, it stops submitting further names from that
preview. A submission already past its check can still be queued afterwards, and
callbacks can arrive out of order: a confirmation can reach the server before a
change made in the browser. Check the period and names shown before confirming.
Previously authorised queued work may continue after changing period, leaving
Overview, closing the section or preview expiry. Turning artwork off invalidates
queued and in-flight work, subject to the request race described below. An in-flight
network request cannot be recalled.
The preview uses the same UTC end-date selection and ranking as Overview and
never downloads albums. The launcher remains limited to the all-time top 10.
Each browser page retains a compact render signature, so unchanged polls do not
resend the gallery; changing images or consent still produces an update. The
all-time gallery continues to check the cache on each poll so expired or changed
results can be noticed. The Overview callback reserves confirmation under its
preview lock but does not hold that lock during cache checks or consent persistence.
The service still serialises its consent, cache and pacing-marker filesystem
operations with its own lock, so slow storage can delay consent checks, request
submission and revocation. A callback can also finish rendering after invalidation;
an image already delivered to the browser may remain until the next update.
Requests already queued before revocation remain subject to the revocation and
network race described below.

Close the dashboard before running it: the cache cannot be shared concurrently.
A nonblocking, advisory operating-system lock permits
only one service instance per cache directory, across processes. A second instance
raises `RuntimeError` rather than independently using the cache or consent. The
lock remains held after `close()` until any running worker exits; try again later
if a request is still in flight. All users of the directory must cooperate with
this lock, and the lock file must not be deleted or replaced while in use.
The service supports macOS (the project target) and Linux, using `fcntl.flock`;
platforms without `fcntl` are not supported. Use a local filesystem: advisory
locking on network filesystems can depend on the filesystem, mount options and
server configuration, so cross-process or cross-host exclusivity is not assured.

Before a first network request, an empty `request-started` marker and its
directory are synchronised. If the marker exists on startup, the service waits
a full minute before its first request, conservatively covering a 429 received
by the previous process. The marker contains no listening information; do not
remove or replace it. A marker synchronisation failure stops all requests for
that session. This depends on filesystem durability and all users of the cache
cooperating with its lock. Separate cache directories do not coordinate pacing.

```python
from src.artwork import ArtworkService

service = ArtworkService()  # project/data/cache/audiodb; pass a Path to override
service.set_consent(True)  # only after the user explicitly agrees
future = service.fetch_album("Example Artist", "Example Album")
# In a later callback, after future.done():
artwork = future.result()  # Artwork(data: bytes, content_type: str), or None
service.set_consent(False)
service.close()
```

The default directory is anchored to the project, independent of the working
directory. A different explicit directory has independent consent and pacing;
earlier caches created relative to another working directory are not migrated.

Every dashboard route requires a Host allowed by the bind address and port
configured by `DashboardApp.run()`, not by request or forwarded headers. The
launcher binds `127.0.0.1`; both `127.0.0.1` and `localhost` are accepted on
the configured port. Explicit numeric IP bindings accept only that IP, with
brackets for IPv6. Wildcard binds such as `0.0.0.0` and `::` are rejected before
the server starts. To access the dashboard remotely, explicitly bind the desired
numeric IP. `localhost` binds IPv4 loopback, not IPv6. Other hostnames, IPv6
scope identifiers and port 0 are rejected at startup.
Port 80 also accepts a portless Host. Before `run()`, including direct WSGI use,
the only accepted authorities are `127.0.0.1:8050`, `localhost:8050`, and
portless `localhost` (the Flask test client default). Direct WSGI deployments
on other authorities and HTTPS reverse proxies are not supported.

If an Origin is supplied it must match the HTTP Host; cross-site fetch metadata
is rejected. The artwork callback additionally requires an Origin. Embedding
is disabled to prevent clickjacking. These checks protect against web origins and
DNS rebinding, not malicious local programs. Explicit remote binding is
unauthenticated: any remote client able to connect can forge the Host header,
so Host validation is not LAN authentication. Do not expose the dashboard to
untrusted networks.

`consent` is a read-only boolean, defaults to false and is remembered across
clean restarts. Only pass `True` after explaining that artist and album names will
be sent to TheAudioDB. While disabled, fetches return a completed future containing
None. Disabling invalidates pending work, including work queued before a
subsequent re-enable, and deletes cached entries.

Before permitting requests, the service creates and synchronises a `consent-session`
marker and its directory. An existing marker means the previous session did not
finish safely: startup purges the artwork cache before returning, consent is
disabled and the read-only `consent_recovery_required` property is true. If that
purge fails, opening the service raises and leaves the marker for another attempt.
Call `set_consent(False)` to retry saving revocation and deleting the cache before
offering a fresh opt-in. The marker remains while the
service is active, and a clean `close()` removes it only if no consent operation
is awaiting recovery. An abrupt exit or even an initialisation error after marker
creation can therefore require recovery, including when no revocation was attempted.
The marker and consent files must not be deleted, replaced or modified externally.

`set_consent` raises on persistence or cache-deletion errors. Any failed consent
change leaves the running service disabled and requires a successful
`set_consent(False)` before enabling again. Disabling, and a failed attempt to
enable consent, attempt cache deletion even when writing the preference fails.
If both persistence and deletion fail, the deletion error is raised with the
persistence error as its context. **An exception is not successful revocation or
proof of cache deletion.** The marker normally prevents a restart from silently
using an older enabled preference; communicate the error, fix storage and retry.
Opening the service fails if it cannot establish the marker. `close()` can also
raise on storage errors; callers must report them, not claim a clean close.

The preference is written to a temporary file, synchronised, atomically replaced,
and the directory synchronised; the marker is synchronised before requests are
allowed. These steps depend on the operating system, filesystem and hardware
honouring their durability and locking guarantees. Power loss, filesystem damage,
external changes, backups or storage that misreports synchronisation can defeat
them. If all writes are denied before any marker exists, no software-only scheme
can durably record a new revocation. A caller that cannot open the service or save
revocation must visibly report failure and must not proceed with artwork requests.
If the service cannot be opened to record revocation and storage is later restored,
the old preference can still be enabled on a later start. The user must be told to
retry revocation; no persistent warning is possible if all writes are denied.
On macOS, ordinary `fsync` is not a guarantee that a device's volatile cache has
reached stable media.

No locks are held during network I/O; neither disabling nor closing waits for a
connection. Each request reserves its pacing slot under a lock and rechecks
authorisation after preparing the request, just before the network call. Revocation
can still occur in the gap between that check and the call. Such an
already-authorised request may start or complete after revocation
and cannot be recalled. No further request is authorised for the old generation,
and its response cannot populate the cache. Network calls use an eight-second
socket timeout, not a guaranteed total deadline.

`fetch_artist(artist)` and `fetch_album(artist, album)` return a
`concurrent.futures.Future` without waiting for network access. Local filesystem
and SQLite operations, including cache cleanup, are synchronous and can take
time in construction, fetch, consent changes and close. Do not call `result()`
on a dashboard thread until the future is done. Both return
`None` for a miss, failure, disabled consent, empty name, or a full queue (128
queued items or 128 distinct outstanding requests). Duplicate in-flight
lookups share a future: callers must not cancel it if other callers may depend on
it. Revocation and `close()` cancel queued futures and invalidate running work;
a cancelled future raises `CancelledError` from `result()`, whereas invalidated
running work returns `None`. Future callbacks may run synchronously during
cancellation. `close()` does not wait for the worker, but a running network
read may delay Python interpreter exit because `ThreadPoolExecutor` threads are
joined at shutdown. The socket timeout is not a total request deadline.

If cache cleanup, reading or writing fails during a fetch, the service stops
authorising further lookups for the lifetime of that instance, including queued
work. This prevents repeated requests without a reliable cache. A validated image
already fetched when a write fails is still returned to its caller, but is not
guaranteed to be cached. Fix the storage problem and create a new service to
retry; consent and revocation behaviour remain unchanged. Construction and
explicit consent changes can still raise storage errors.

Results are exact case-insensitive, whitespace-trimmed matches; an album must
match both its title and artist. Images must come from HTTPS
`r2.theaudiodb.com`, without redirects, and decode as JPEG, PNG or WebP with
matching content type, at most 5 MiB and 16 million pixels. API responses are
limited to 1 MiB. Requests are serialised and paced three seconds apart,
including image downloads; a 429 delays subsequent requests for at least one
minute. Successful images are cached for 30 days, misses and unsuitable images
for seven days, and network or malformed-response failures for five minutes.
Expired entries are ignored and deleted at startup and on subsequent fetches;
without further activity they may remain until the next startup. Cache entries
use hashed lookup keys and contain image bytes, not source metadata. The lookup
keys are unsalted and can be guessed by hashing candidate artist and album names;
they do not provide confidentiality. SQLite secure deletion is enabled, but this
is not a guarantee of erasure from backups, filesystem snapshots or
storage-device remnants.

When an integration displays an image, it must attribute and link to
TheAudioDB, respect applicable image licences and provide a graceful placeholder
when no image is available. See `docs/api/theaudiodb.md` for source terms.
