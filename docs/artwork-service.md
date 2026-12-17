# Artwork service

`src.artwork.ArtworkService` is a standalone foundation; it is not connected to
the dashboard or launchers. A nonblocking, advisory operating-system lock permits
only one service instance per cache directory, across processes. A second instance
raises `RuntimeError` rather than independently using the cache or consent. The
lock remains held after `close()` until any running worker exits; try again later
if a request is still in flight. All users of the directory must cooperate with
this lock, and the lock file must not be deleted or replaced while in use.
The service supports macOS (the project target) and Linux, using `fcntl.flock`;
platforms without `fcntl` are not supported. Use a local filesystem: advisory
locking on network filesystems can depend on the filesystem, mount options and
server configuration, so cross-process or cross-host exclusivity is not assured.

The request pacing deadline is not persisted across service restarts. Exclusivity
therefore does not by itself ensure pacing across successive processes. A future
pre-download launcher must coordinate this as well as consent and revocation; it
must not bypass the lock or silently run another instance.

```python
from src.artwork import ArtworkService

service = ArtworkService()  # data/cache/audiodb; pass a Path to override
service.set_consent(True)  # only after the user explicitly agrees
future = service.fetch_album("Example Artist", "Example Album")
# In a later callback, after future.done():
artwork = future.result()  # Artwork(data: bytes, content_type: str), or None
service.set_consent(False)
service.close()
```

`consent` is a read-only boolean, defaults to false and is persisted across
restarts. Only pass `True` after explaining that artist and album names will be
sent to TheAudioDB. While disabled, fetches return a completed future containing
None. Disabling invalidates pending work, including work queued before a
subsequent re-enable, and deletes cached entries. `consent` describes the running
instance; after a failed persistence operation it does not prove what is on disk.

`set_consent` raises on persistence or cache-deletion errors. A failed enable
leaves the running service disabled. A failed disable immediately leaves the
running service disabled and blocks re-enabling until `set_consent(False)`
succeeds. It also attempts cache deletion even when writing the preference fails.
**Do not treat an exception as durable revocation:** the previous enabled
preference may still be on disk, and the cache may not have been deleted. Fix the
storage problem and retry disabling on the same instance before closing or
restarting it. If restarted before a successful retry, consent may be enabled
again because the new instance can read the previous enabled preference; it may
then send requests. There is no way to guarantee durable revocation if storage
refuses writes.

No locks are held during network I/O; neither disabling nor closing waits for a
connection. Each request is authorised under a lock immediately before the
network call, but revocation can occur in the gap between that check and the
call. Such an already-authorised request may start or complete after revocation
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

When a future integration displays an image, it must attribute and link to
TheAudioDB, respect applicable image licences and provide a graceful placeholder
when no image is available. See `docs/api/theaudiodb.md` for source terms.
