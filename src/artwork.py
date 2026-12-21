"""Local, consent-aware TheAudioDB artwork retrieval."""

import fcntl
import hashlib
import http.client
import io
import json
import os
import sqlite3
import struct
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import warnings
from collections import deque
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from PIL import Image, UnidentifiedImageError

REQUEST_INTERVAL = 3.0
_RESTART_DELAY = 60.0
_API = "https://www.theaudiodb.com/api/v1/json/123/"
_IMAGE_LIMIT = 5 * 1024 * 1024
_JSON_LIMIT = 1024 * 1024
_PIXEL_LIMIT = 16_000_000
_POSITIVE_TTL = 30 * 86400
_NEGATIVE_TTL = 7 * 86400
_FAILURE_TTL = 300


@dataclass(frozen=True)
class Artwork:
    """Validated image bytes and their media type."""

    data: bytes
    content_type: str


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class ArtworkService:
    """Fetch and cache artwork in a single background worker."""

    def __init__(
        self,
        directory: Path = Path(__file__).resolve().parent.parent / "data/cache/audiodb",
    ) -> None:
        self._directory = Path(directory)
        self._directory.mkdir(parents=True, exist_ok=True)
        self._directory_lock = (self._directory / ".lock").open("a+b")
        try:
            fcntl.flock(self._directory_lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as error:
            self._directory_lock.close()
            raise RuntimeError("Artwork cache is already in use") from error
        except BaseException:
            self._directory_lock.close()
            raise
        self._lock = threading.RLock()
        self._wake = threading.Event()
        self._generation = 0
        self._revocation_listeners: list[Callable[[], None]] = []
        self._revocation_pending = False
        self._cache_failed = False
        self._closed = False
        self._next_request = (
            time.monotonic() + _RESTART_DELAY
            if (self._directory / "request-started").exists()
            else 0.0
        )
        self._request_marker_ready = False
        self._pending: dict[str, Future[Artwork | None]] = {}
        self._queue: deque[tuple[Future[Artwork | None], str, str, str, str, int]] = (
            deque()
        )
        self._worker_active = False
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="artwork")
        try:
            self._opener = urllib.request.build_opener(_NoRedirect())
            marker = self._directory / "consent-session"
            try:
                session = marker.open("x")
            except FileExistsError:
                self._revocation_pending = True
                session = marker.open("r")
            with session:
                session.flush()
                os.fsync(session.fileno())
            self._sync_directory()
            try:
                self._consent = (
                    not self._revocation_pending
                    and json.loads((self._directory / "consent.json").read_text())
                    is True
                )
            except (OSError, ValueError, RecursionError):
                self._consent = False
            self._db = sqlite3.connect(
                self._directory / "artwork.sqlite3", check_same_thread=False
            )
            try:
                self._db.execute("PRAGMA secure_delete = ON")
                self._db.execute(
                    "CREATE TABLE IF NOT EXISTS artwork (key TEXT PRIMARY KEY, expires REAL NOT NULL, data BLOB, media_type TEXT)"
                )
                if self._revocation_pending:
                    self._db.execute("DELETE FROM artwork")
                else:
                    self._db.execute(
                        "DELETE FROM artwork WHERE expires <= ?", (time.time(),)
                    )
                self._db.commit()
            except BaseException:
                self._db.close()
                raise
        except BaseException:
            self._executor.shutdown(wait=False, cancel_futures=True)
            self._directory_lock.close()
            raise

    def _sync_directory(self) -> None:
        descriptor = os.open(self._directory, os.O_RDONLY)
        try:
            os.fsync(descriptor)
        finally:
            os.close(descriptor)

    @property
    def consent(self) -> bool:
        """Whether the user has allowed requests.

        Returns False while a failed or interrupted revocation is pending, even if
        the stored preference still reads True. Call ``set_consent(False)`` to
        complete recovery. Does not raise.

        :return: True only when consent is stored and no revocation is pending.
        """
        with self._lock:
            return self._consent

    @property
    def consent_generation(self) -> int:
        """Return the revocation generation for binding a temporary authorisation."""
        with self._lock:
            return self._generation

    def add_revocation_listener(self, listener: Callable[[], None]) -> None:
        """Register a callback invoked after consent is revoked or enabling fails."""
        with self._lock:
            self._revocation_listeners.append(listener)

    @property
    def consent_recovery_required(self) -> bool:
        """Whether revocation must be retried before consent can be enabled.

        Set after a failed revocation, a failed enable, or an interrupted session.
        Clears once ``set_consent(False)`` succeeds. Does not raise.

        :return: True when ``set_consent(False)`` must succeed before enabling.
        """
        with self._lock:
            return self._revocation_pending

    @property
    def cache_failed(self) -> bool:
        """Whether cache or pacing storage has failed for this session."""
        with self._lock:
            return self._cache_failed

    def set_consent(self, enabled: bool) -> None:
        """Remember consent; disabling invalidates queued and in-flight work.

        Disabling (or a failed enable) fails closed first: consent is treated as off
        and cached artwork is purged, even if persisting the preference then fails.
        A failed write leaves ``consent_recovery_required`` True; retry
        ``set_consent(False)`` to recover. Enabling is refused until recovery
        succeeds.

        :param enabled: Explicit consent to send artist and album names.
        :raises TypeError: If ``enabled`` is not a bool.
        :raises RuntimeError: If the service is closed, or enabling is attempted
            while revocation recovery is pending.
        :raises sqlite3.Error: If purging cached artwork fails.
        :raises OSError: If the consent preference cannot be written or synced.
        """
        if not isinstance(enabled, bool):
            raise TypeError("Consent must be a bool")
        cancelled: list[Future[Artwork | None]] = []
        generation = self.consent_generation
        try:
            with self._lock:
                if self._closed:
                    raise RuntimeError("Artwork service is closed")
                if enabled and self._revocation_pending:
                    raise RuntimeError(
                        "Retry failed revocation before enabling consent"
                    )
                if not enabled:
                    self._consent = False
                    self._revocation_pending = True
                    self._generation += 1
                    self._wake.set()
                    cancelled = [item[0] for item in self._queue]
                    self._queue.clear()
                    self._pending.clear()
                temporary = self._directory / "consent.tmp"
                try:
                    with temporary.open("w") as preference:
                        preference.write(json.dumps(enabled))
                        preference.flush()
                        os.fsync(preference.fileno())
                    temporary.replace(self._directory / "consent.json")
                    self._sync_directory()
                except BaseException:
                    self._consent = False
                    self._revocation_pending = True
                    if enabled:
                        self._generation += 1
                        self._wake.set()
                        cancelled = [item[0] for item in self._queue]
                        self._queue.clear()
                        self._pending.clear()
                    raise
                finally:
                    if not enabled or self._revocation_pending:
                        with self._db:
                            self._db.execute("DELETE FROM artwork")
                self._consent = enabled
                self._revocation_pending = False
        finally:
            for future in cancelled:
                future.cancel()
            with self._lock:
                listeners = (
                    list(self._revocation_listeners)
                    if self._generation != generation
                    else []
                )
            for listener in listeners:
                try:
                    listener()
                except Exception:
                    pass

    def fetch_artist(self, artist: str) -> Future[Artwork | None]:
        """Queue an artist lookup. :param artist: Artist name. :return: Result future."""
        return self._submit("artist", artist, "")

    def fetch_artist_for_generation(
        self, artist: str, generation: int
    ) -> Future[Artwork | None]:
        """Queue only if consent has not been revoked since the preview.

        :param artist: Artist name
        :param generation: Generation captured when the preview was made
        :return: Result future, or a completed None future if no longer authorised
        """
        return self._submit("artist", artist, "", generation)

    def fetch_album(self, artist: str, album: str) -> Future[Artwork | None]:
        """Queue an album lookup. :param artist: Album artist. :param album: Title. :return: Result future."""
        return self._submit("album", artist, album)

    def _submit(
        self, kind: str, artist: str, album: str, generation: int | None = None
    ) -> Future[Artwork | None]:
        key = hashlib.sha256(
            json.dumps(
                [kind, artist.casefold().strip(), album.casefold().strip()],
                ensure_ascii=False,
            ).encode()
        ).hexdigest()
        with self._lock:
            if (
                self._closed
                or not self._consent
                or (generation is not None and generation != self._generation)
                or self._cache_failed
                or not artist.strip()
                or (kind == "album" and not album.strip())
            ):
                return self._completed(None)
            try:
                with self._db:
                    self._db.execute(
                        "DELETE FROM artwork WHERE expires <= ?", (time.time(),)
                    )
                row = self._db.execute(
                    "SELECT data, media_type, expires FROM artwork WHERE key = ? AND expires > ?",
                    (key, time.time()),
                ).fetchone()
            except sqlite3.Error:
                self._cache_failed = True
                return self._completed(None)
            if row is not None:
                completed = self._completed(
                    Artwork(row[0], row[1]) if row[0] is not None else None
                )
                completed.cache_ttl_remaining = max(0.0, row[2] - time.time())
                return completed
            if key in self._pending:
                return self._pending[key]
            if len(self._pending) >= 128 or len(self._queue) >= 128:
                return self._completed(None)
            future: Future[Artwork | None] = Future()
            self._pending[key] = future
            future.add_done_callback(lambda completed: self._forget(key, completed))
            self._queue.append((future, key, kind, artist, album, self._generation))
            if not self._worker_active:
                self._worker_active = True
                self._executor.submit(self._run_queue)
            return future

    def _run_queue(self) -> None:
        relinquished = False
        try:
            while True:
                with self._lock:
                    if not self._queue:
                        self._worker_active = False
                        if self._closed:
                            self._directory_lock.close()
                        relinquished = True
                        return
                    future, key, kind, artist, album, generation = self._queue.popleft()
                    if not future.set_running_or_notify_cancel():
                        continue
                try:
                    result = self._lookup(key, kind, artist, album, generation)
                except BaseException as error:
                    future.set_exception(error)
                    if not isinstance(error, Exception):
                        raise
                else:
                    future.set_result(result)
        finally:
            if not relinquished:
                with self._lock:
                    self._cache_failed = True
                    cancelled = [item[0] for item in self._queue]
                    self._queue.clear()
                try:
                    for future in cancelled:
                        future.cancel()
                finally:
                    with self._lock:
                        self._worker_active = False
                        if self._closed:
                            self._directory_lock.close()

    @staticmethod
    def _completed(value: Artwork | None) -> Future[Artwork | None]:
        future: Future[Artwork | None] = Future()
        future.set_result(value)
        return future

    def _forget(self, key: str, future: Future[Artwork | None]) -> None:
        with self._lock:
            if self._pending.get(key) is future:
                del self._pending[key]

    def _allowed(self, generation: int) -> bool:
        return (
            not self._closed
            and self._consent
            and not self._cache_failed
            and self._generation == generation
        )

    def _request(self, url: str, limit: int, generation: int) -> tuple[bytes, str]:
        while True:
            with self._lock:
                if not self._allowed(generation):
                    raise InterruptedError()
                delay = self._next_request - time.monotonic()
                if delay <= 0:
                    if not self._request_marker_ready:
                        try:
                            with (self._directory / "request-started").open(
                                "a+b"
                            ) as marker:
                                marker.flush()
                                os.fsync(marker.fileno())
                            self._sync_directory()
                            self._request_marker_ready = True
                        except OSError:
                            self._cache_failed = True
                            raise
                    # Authorisation is reserved here; no lock is held during I/O.
                    self._next_request = time.monotonic() + REQUEST_INTERVAL
                    break
                self._wake.clear()
            self._wake.wait(delay)
        request = urllib.request.Request(
            url, headers={"User-Agent": "ListeningHistoryArtwork/1.0"}
        )
        with self._lock:
            if not self._allowed(generation):
                raise InterruptedError()
        try:
            response = self._opener.open(request, timeout=8)
        except urllib.error.HTTPError as error:
            try:
                if error.code == 429:
                    with self._lock:
                        self._next_request = max(
                            self._next_request, time.monotonic() + 60
                        )
            finally:
                error.close()
            raise
        with response:
            data = response.read(limit + 1)
            if len(data) > limit:
                raise ValueError("Response too large")
            return (
                data,
                response.headers.get("Content-Type", "")
                .split(";", 1)[0]
                .strip()
                .lower(),
            )

    def _lookup(
        self, key: str, kind: str, artist: str, album: str, generation: int
    ) -> Artwork | None:
        result = None
        ttl = _FAILURE_TTL
        try:
            query = {"s": artist}
            if kind == "album":
                query["a"] = album
            endpoint = "searchalbum.php" if kind == "album" else "search.php"
            data, _ = self._request(
                _API + endpoint + "?" + urllib.parse.urlencode(query),
                _JSON_LIMIT,
                generation,
            )
            payload = json.loads(data)
            if not isinstance(payload, dict):
                raise ValueError("Invalid search response")
            candidates = payload.get("album" if kind == "album" else "artists") or []
            if not isinstance(candidates, list):
                raise ValueError("Invalid search results")
            match = next(
                (
                    item
                    for item in candidates
                    if isinstance(item, dict)
                    and isinstance(item.get("strArtist"), str)
                    and item["strArtist"].strip().casefold()
                    == artist.strip().casefold()
                    and (
                        kind == "artist"
                        or (
                            isinstance(item.get("strAlbum"), str)
                            and item["strAlbum"].strip().casefold()
                            == album.strip().casefold()
                        )
                    )
                ),
                None,
            )
            url = (
                match.get("strAlbumThumb" if kind == "album" else "strArtistThumb")
                if match
                else None
            )
            ttl = _NEGATIVE_TTL
            if isinstance(url, str) and self._safe_image_url(url):
                ttl = _FAILURE_TTL
                image, media_type = self._request(url, _IMAGE_LIMIT, generation)
                result = self._validate_image(image, media_type)
                ttl = _POSITIVE_TTL if result else _NEGATIVE_TTL
        except InterruptedError:
            return None
        except (
            OSError,
            ValueError,
            TypeError,
            RecursionError,
            OverflowError,
            http.client.HTTPException,
        ):
            pass
        with self._lock:
            if not self._allowed(generation):
                return None
            try:
                with self._db:
                    self._db.execute(
                        "INSERT OR REPLACE INTO artwork VALUES (?, ?, ?, ?)",
                        (
                            key,
                            time.time() + ttl,
                            result.data if result else None,
                            result.content_type if result else None,
                        ),
                    )
            except sqlite3.Error:
                self._cache_failed = True
        return result

    @staticmethod
    def _safe_image_url(url: str) -> bool:
        try:
            parsed = urllib.parse.urlsplit(url)
            return (
                parsed.scheme == "https"
                and parsed.hostname == "r2.theaudiodb.com"
                and parsed.port in (None, 443)
                and parsed.username is None
                and parsed.password is None
            )
        except ValueError:
            return False

    @staticmethod
    def _validate_image(data: bytes, media_type: str) -> Artwork | None:
        formats = {"image/jpeg": "JPEG", "image/png": "PNG", "image/webp": "WEBP"}
        if media_type not in formats:
            return None
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("error", Image.DecompressionBombWarning)
                with Image.open(io.BytesIO(data)) as image:
                    if (
                        image.format != formats[media_type]
                        or image.width * image.height > _PIXEL_LIMIT
                    ):
                        return None
                    image.verify()
            return Artwork(data, media_type)
        except (
            OSError,
            ValueError,
            SyntaxError,
            EOFError,
            IndexError,
            OverflowError,
            RecursionError,
            struct.error,
            UnidentifiedImageError,
            Image.DecompressionBombError,
            Image.DecompressionBombWarning,
        ):
            return None

    def close(self) -> None:
        """Stop accepting work and invalidate outstanding requests without waiting.

        Removes the session marker so the next start can detect a clean exit. If
        the marker is missing or cannot be removed, the error is raised rather than
        masked; the service is still closed, and if the marker remains the next
        start requires consent recovery. Repeated calls after a successful close
        are no-ops.

        :raises OSError: If the session marker cannot be removed or synced
            (including ``FileNotFoundError`` when it is missing).
        """
        cancelled: list[Future[Artwork | None]] = []
        try:
            with self._lock:
                if self._closed:
                    return
                self._closed = True
                self._generation += 1
                self._wake.set()
                cancelled = [item[0] for item in self._queue]
                self._queue.clear()
                self._pending.clear()
                self._executor.shutdown(wait=False)
                try:
                    self._db.close()
                    if not self._revocation_pending:
                        (self._directory / "consent-session").unlink()
                        self._sync_directory()
                finally:
                    if not self._worker_active:
                        self._directory_lock.close()
        finally:
            for future in cancelled:
                future.cancel()
