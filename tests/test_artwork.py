from src.artwork import ArtworkService
import io
import inspect
import json
import subprocess
import sys
import sqlite3
import threading
import time
import urllib.error
from concurrent.futures import CancelledError, ThreadPoolExecutor
from pathlib import Path

import pytest
from PIL import Image


def test_default_directory_is_independent_of_current_working_directory(
    tmp_path, monkeypatch
):
    default = inspect.signature(ArtworkService).parameters["directory"].default
    assert default == Path(__file__).resolve().parents[1] / "data/cache/audiodb"
    monkeypatch.chdir(tmp_path)
    assert inspect.signature(ArtworkService).parameters["directory"].default == default


def image_bytes():
    output = io.BytesIO()
    Image.new("RGB", (2, 2), "red").save(output, format="PNG")
    return output.getvalue()


class Response:
    def __init__(self, body, content_type):
        self.body = io.BytesIO(body)
        self.headers = {"Content-Type": content_type}

    def read(self, size=-1):
        return self.body.read(size)

    def __enter__(self):
        return self

    def __exit__(self, *args):
        pass


def test_restart_respects_rate_limit_after_previous_request(tmp_path, monkeypatch):
    calls = []

    def open_url(self, request, timeout):
        calls.append(time.monotonic())
        if len(calls) == 1:
            raise urllib.error.HTTPError(request.full_url, 429, "limited", {}, None)
        return Response(b'{"artists": null}', "application/json")

    monkeypatch.setattr("urllib.request.OpenerDirector.open", open_url)
    monkeypatch.setattr("src.artwork._RESTART_DELAY", 0.2)
    service = ArtworkService(tmp_path)
    service.set_consent(True)
    assert service.fetch_artist("First").result(timeout=2) is None
    service.close()
    service = ArtworkService(tmp_path)
    start = time.monotonic()
    assert service.fetch_artist("Second").result(timeout=2) is None
    assert calls[1] - start >= 0.18
    service.close()


def test_pacing_marker_sync_failure_prevents_network(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(
        "urllib.request.OpenerDirector.open", lambda *args, **kwargs: calls.append(1)
    )
    service = ArtworkService(tmp_path)
    service.set_consent(True)
    with monkeypatch.context() as patch:
        patch.setattr("os.fsync", lambda _: (_ for _ in ()).throw(OSError("disk")))
        assert service.fetch_artist("First").result(timeout=2) is None
    assert service.cache_failed
    assert service.fetch_artist("Second").result(timeout=2) is None
    assert calls == []
    service.close()


def test_cache_directory_is_exclusive_across_processes(tmp_path):
    service = ArtworkService(tmp_path)
    script = (
        "import sys; from pathlib import Path; from src.artwork import ArtworkService; "
        "ArtworkService(Path(sys.argv[1]))"
    )
    try:
        result = subprocess.run(
            [sys.executable, "-c", script, str(tmp_path)],
            cwd=Path(__file__).resolve().parents[1],
            capture_output=True,
            text=True,
            timeout=10,
        )
        assert result.returncode != 0
        assert "already in use" in result.stderr
    finally:
        service.close()
    reopened = ArtworkService(tmp_path)
    reopened.close()


@pytest.mark.parametrize("close_before_exit", [False, True])
def test_unexpected_worker_exit_releases_lock_on_close(
    tmp_path, monkeypatch, close_before_exit
):
    started = threading.Event()
    release = threading.Event()
    worker_done = threading.Event()

    class ObservedExecutor(ThreadPoolExecutor):
        def submit(self, fn, *args, **kwargs):
            future = super().submit(fn, *args, **kwargs)
            future.add_done_callback(lambda _: worker_done.set())
            return future

    def fail_lookup(*args):
        started.set()
        assert release.wait(5)
        raise SystemExit("unexpected worker exit")

    monkeypatch.setattr("src.artwork.ThreadPoolExecutor", ObservedExecutor)
    monkeypatch.setattr(ArtworkService, "_lookup", fail_lookup)
    service = ArtworkService(tmp_path)
    service.set_consent(True)
    first = service.fetch_artist("First")
    assert started.wait(2)
    queued = service.fetch_artist("Queued")
    try:
        if close_before_exit:
            service.close()
        with pytest.raises(RuntimeError, match="already in use"):
            ArtworkService(tmp_path)
    finally:
        release.set()
    assert worker_done.wait(2)
    with pytest.raises(SystemExit, match="unexpected worker exit"):
        first.result(timeout=2)
    assert queued.cancelled()
    if not close_before_exit:
        assert service.fetch_artist("Later").result(timeout=2) is None
        with pytest.raises(RuntimeError, match="already in use"):
            ArtworkService(tmp_path)
        service.close()
    reopened = ArtworkService(tmp_path)
    reopened.close()


def test_failed_initialisation_releases_cache_directory(tmp_path, monkeypatch):
    with monkeypatch.context() as patch:
        patch.setattr(
            "src.artwork.sqlite3.connect",
            lambda *args, **kwargs: (_ for _ in ()).throw(
                sqlite3.OperationalError("storage unavailable")
            ),
        )
        with pytest.raises(sqlite3.OperationalError):
            ArtworkService(tmp_path)
    service = ArtworkService(tmp_path)
    service.close()


def test_close_releases_lock_after_worker_awaiting_start(tmp_path, monkeypatch):
    release = threading.Event()
    started = threading.Event()

    class DelayedExecutor(ThreadPoolExecutor):
        def submit(self, fn, *args, **kwargs):
            def wait_then_run():
                started.set()
                assert release.wait(5)
                return fn(*args, **kwargs)

            return super().submit(wait_then_run)

    monkeypatch.setattr("src.artwork.ThreadPoolExecutor", DelayedExecutor)
    service = ArtworkService(tmp_path)
    service.set_consent(True)
    future = service.fetch_artist("Example")
    assert started.wait(2)
    service.close()
    assert future.cancelled()
    with pytest.raises(RuntimeError, match="already in use"):
        ArtworkService(tmp_path)
    release.set()
    deadline = time.monotonic() + 2
    while True:
        try:
            reopened = ArtworkService(tmp_path)
            break
        except RuntimeError:
            if time.monotonic() >= deadline:
                raise
            time.sleep(0.01)
    reopened.close()


def test_cache_directory_stays_locked_until_closed_worker_finishes(
    tmp_path, monkeypatch
):
    started = threading.Event()
    release = threading.Event()

    def open_url(self, request, timeout):
        started.set()
        assert release.wait(5)
        return Response(b'{"artists": null}', "application/json")

    monkeypatch.setattr("urllib.request.OpenerDirector.open", open_url)
    service = ArtworkService(tmp_path)
    service.set_consent(True)
    future = service.fetch_artist("Example")
    assert started.wait(2)
    try:
        service.close()
        with pytest.raises(RuntimeError, match="already in use"):
            ArtworkService(tmp_path)
    finally:
        release.set()
        assert future.result(timeout=2) is None
    # The worker may still be unwinding after completing the future.
    deadline = time.monotonic() + 2
    while True:
        try:
            reopened = ArtworkService(tmp_path)
            break
        except RuntimeError:
            if time.monotonic() >= deadline:
                raise
            time.sleep(0.01)
    reopened.close()


@pytest.mark.parametrize("failure", ["prune", "read"])
def test_cache_read_failure_returns_none_without_network(
    tmp_path, monkeypatch, failure
):
    state = {"failure": None}
    connect = sqlite3.connect

    class FaultyConnection(sqlite3.Connection):
        def execute(self, sql, *args):
            if (state["failure"] == "prune" and sql.startswith("DELETE")) or (
                state["failure"] == "read" and sql.startswith("SELECT")
            ):
                raise sqlite3.OperationalError("storage unavailable")
            return super().execute(sql, *args)

    monkeypatch.setattr(
        "src.artwork.sqlite3.connect",
        lambda *args, **kwargs: connect(*args, **kwargs, factory=FaultyConnection),
    )
    calls = []
    monkeypatch.setattr(
        "urllib.request.OpenerDirector.open", lambda *args, **kwargs: calls.append(args)
    )
    service = ArtworkService(tmp_path)
    service.set_consent(True)
    state["failure"] = failure
    assert service.fetch_artist("Example").result(timeout=2) is None
    state["failure"] = None
    assert service.fetch_artist("Example").result(timeout=2) is None
    assert calls == []
    service.set_consent(False)
    service.set_consent(True)
    assert service.fetch_artist("Example").result(timeout=2) is None
    service.close()


@pytest.mark.parametrize("failure", ["insert", "commit"])
def test_cache_write_failure_returns_artwork_and_stops_further_requests(
    tmp_path, monkeypatch, failure
):
    state = {"failure": None, "inserting": False}
    connect = sqlite3.connect

    class FaultyConnection(sqlite3.Connection):
        def execute(self, sql, *args):
            if sql.startswith("INSERT"):
                state["inserting"] = True
                if state["failure"] == "insert":
                    raise sqlite3.OperationalError("storage unavailable")
            return super().execute(sql, *args)

        def __exit__(self, *args):
            if state["inserting"] and state["failure"] == "commit":
                state["inserting"] = False
                super().__exit__(
                    sqlite3.OperationalError, sqlite3.OperationalError(), None
                )
                raise sqlite3.OperationalError("commit failed")
            state["inserting"] = False
            return super().__exit__(*args)

    monkeypatch.setattr(
        "src.artwork.sqlite3.connect",
        lambda *args, **kwargs: connect(*args, **kwargs, factory=FaultyConnection),
    )
    calls = []
    started = threading.Event()
    release = threading.Event()

    def open_url(self, request, timeout):
        calls.append(request.full_url)
        if "search.php" in request.full_url:
            started.set()
            assert release.wait(5)
            data = {
                "artists": [
                    {
                        "strArtist": "Example",
                        "strArtistThumb": "https://r2.theaudiodb.com/example.png",
                    }
                ]
            }
            return Response(json.dumps(data).encode(), "application/json")
        return Response(image_bytes(), "image/png")

    monkeypatch.setattr("urllib.request.OpenerDirector.open", open_url)
    monkeypatch.setattr("src.artwork.REQUEST_INTERVAL", 0)
    service = ArtworkService(tmp_path)
    service.set_consent(True)
    state["failure"] = failure
    first = service.fetch_artist("Example")
    assert started.wait(2)
    queued = service.fetch_artist("Already queued")
    release.set()
    result = first.result(timeout=2)
    assert result.data == image_bytes()
    assert queued.result(timeout=2) is None
    state["failure"] = None
    assert service.fetch_artist("Example").result(timeout=2) is None
    assert service.fetch_artist("Another").result(timeout=2) is None
    assert len(calls) == 2
    with connect(tmp_path / "artwork.sqlite3") as connection:
        assert connection.execute("SELECT COUNT(*) FROM artwork").fetchone()[0] == 0
    service.set_consent(False)
    service.close()


def test_consent_defaults_off_and_is_remembered(tmp_path, monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("Network must not be used without consent")

    monkeypatch.setattr("urllib.request.OpenerDirector.open", forbidden)
    service = ArtworkService(tmp_path)
    assert not service.consent
    assert service.fetch_artist("Example Artist").result(timeout=2) is None
    service.set_consent(True)
    service.close()

    service = ArtworkService(tmp_path)
    assert service.consent
    service.set_consent(False)
    service.close()
    service = ArtworkService(tmp_path)
    assert not service.consent
    service.close()


def test_failed_revocation_stays_disabled_until_successful_retry(tmp_path, monkeypatch):
    service = ArtworkService(tmp_path)
    service.set_consent(True)
    replace = Path.replace

    def fail_replace(path, target):
        if path.name == "consent.tmp":
            raise OSError("read-only storage")
        return replace(path, target)

    with monkeypatch.context() as patch:
        patch.setattr(Path, "replace", fail_replace)
        with pytest.raises(OSError, match="read-only storage"):
            service.set_consent(False)
        assert not service.consent
        assert service.fetch_artist("Example").result(timeout=2) is None
        with pytest.raises(RuntimeError, match="revocation"):
            service.set_consent(True)

    service.set_consent(False)
    service.close()
    reopened = ArtworkService(tmp_path)
    assert not reopened.consent
    reopened.close()


def test_failed_revocation_does_not_restore_consent_after_restart(
    tmp_path, monkeypatch
):
    service = ArtworkService(tmp_path)
    service.set_consent(True)
    with monkeypatch.context() as patch:

        def fail_replace(*args):
            raise OSError("read-only storage")

        patch.setattr(Path, "replace", fail_replace)
        with pytest.raises(OSError):
            service.set_consent(False)
        assert not service.consent
    service.close()

    reopened = ArtworkService(tmp_path)
    assert not reopened.consent
    assert reopened.consent_recovery_required
    assert reopened.fetch_artist("Example").result(timeout=2) is None
    with pytest.raises(RuntimeError, match="revocation"):
        reopened.set_consent(True)
    reopened.set_consent(False)
    assert not reopened.consent_recovery_required
    reopened.close()
    reopened = ArtworkService(tmp_path)
    assert not reopened.consent
    reopened.close()


def test_abrupt_exit_requires_recovery_before_reenable(tmp_path, monkeypatch):
    script = (
        "import os, sys; from pathlib import Path; "
        "from src.artwork import ArtworkService; "
        "service = ArtworkService(Path(sys.argv[1])); "
        "service.set_consent(True); "
        "service._db.execute('INSERT INTO artwork VALUES (?, ?, ?, ?)', "
        "('synthetic', 9999999999, b'image', 'image/png')); "
        "service._db.commit(); os._exit(0)"
    )
    subprocess.run(
        [sys.executable, "-c", script, str(tmp_path)],
        cwd=Path(__file__).resolve().parents[1],
        check=True,
        timeout=10,
    )
    monkeypatch.setattr(
        "urllib.request.OpenerDirector.open",
        lambda *args, **kwargs: pytest.fail("Network used before recovery"),
    )
    service = ArtworkService(tmp_path)
    assert not service.consent
    assert service.consent_recovery_required
    with sqlite3.connect(tmp_path / "artwork.sqlite3") as connection:
        assert connection.execute("SELECT COUNT(*) FROM artwork").fetchone()[0] == 0
    assert service.fetch_artist("Example").result(timeout=2) is None
    with pytest.raises(RuntimeError, match="revocation"):
        service.set_consent(True)
    service.set_consent(False)
    service.set_consent(True)
    service.close()
    reopened = ArtworkService(tmp_path)
    assert reopened.consent
    reopened.close()


@pytest.mark.parametrize("failure", ["delete", "commit"])
def test_interrupted_session_purge_failure_prevents_opening(
    tmp_path, monkeypatch, failure
):
    service = ArtworkService(tmp_path)
    service.set_consent(True)
    with sqlite3.connect(tmp_path / "artwork.sqlite3") as connection:
        connection.execute(
            "INSERT INTO artwork VALUES (?, ?, ?, ?)",
            ("synthetic", 9999999999, b"image", "image/png"),
        )
    service.close()
    (tmp_path / "consent-session").touch()
    connect = sqlite3.connect

    class FaultyConnection(sqlite3.Connection):
        def execute(self, sql, *args):
            if failure == "delete" and sql == "DELETE FROM artwork":
                raise sqlite3.OperationalError("purge failed")
            return super().execute(sql, *args)

        def commit(self):
            if failure == "commit":
                raise sqlite3.OperationalError("purge failed")
            return super().commit()

    with monkeypatch.context() as patch:
        patch.setattr(
            "src.artwork.sqlite3.connect",
            lambda *args, **kwargs: connect(*args, **kwargs, factory=FaultyConnection),
        )
        with pytest.raises(sqlite3.OperationalError, match="purge failed"):
            ArtworkService(tmp_path)
    assert (tmp_path / "consent-session").exists()
    with connect(tmp_path / "artwork.sqlite3") as connection:
        assert connection.execute("SELECT COUNT(*) FROM artwork").fetchone()[0] == 1
    reopened = ArtworkService(tmp_path)
    assert not reopened.consent
    assert reopened.consent_recovery_required
    with connect(tmp_path / "artwork.sqlite3") as connection:
        assert connection.execute("SELECT COUNT(*) FROM artwork").fetchone()[0] == 0
    reopened.set_consent(False)
    reopened.close()


def test_recovery_purge_holds_directory_lock(tmp_path, monkeypatch):
    service = ArtworkService(tmp_path)
    service.close()
    (tmp_path / "consent-session").touch()
    connect = sqlite3.connect
    started = threading.Event()
    release = threading.Event()

    class BlockingConnection(sqlite3.Connection):
        def execute(self, sql, *args):
            if sql == "DELETE FROM artwork":
                started.set()
                assert release.wait(5)
            return super().execute(sql, *args)

    monkeypatch.setattr(
        "src.artwork.sqlite3.connect",
        lambda *args, **kwargs: connect(*args, **kwargs, factory=BlockingConnection),
    )
    with ThreadPoolExecutor(max_workers=1) as executor:
        opening = executor.submit(ArtworkService, tmp_path)
        try:
            assert started.wait(2)
            with pytest.raises(RuntimeError, match="already in use"):
                ArtworkService(tmp_path)
        finally:
            release.set()
        reopened = opening.result(timeout=2)
    assert reopened.consent_recovery_required
    reopened.set_consent(False)
    reopened.close()


def test_session_marker_write_failure_prevents_opening_service(tmp_path, monkeypatch):
    service = ArtworkService(tmp_path)
    service.set_consent(True)
    service.close()
    original_open = Path.open

    def fail_marker(path, *args, **kwargs):
        if path.name == "consent-session":
            raise PermissionError("read-only directory")
        return original_open(path, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(Path, "open", fail_marker)
        with pytest.raises(PermissionError, match="read-only directory"):
            ArtworkService(tmp_path)
    reopened = ArtworkService(tmp_path)
    assert reopened.consent
    reopened.close()


def test_failed_cache_purge_requires_recovery_after_restart(tmp_path, monkeypatch):
    connect = sqlite3.connect
    state = {"fail": False}

    class FaultyConnection(sqlite3.Connection):
        def execute(self, sql, *args):
            if state["fail"] and sql == "DELETE FROM artwork":
                raise sqlite3.OperationalError("purge failed")
            return super().execute(sql, *args)

    monkeypatch.setattr(
        "src.artwork.sqlite3.connect",
        lambda *args, **kwargs: connect(*args, **kwargs, factory=FaultyConnection),
    )
    service = ArtworkService(tmp_path)
    service.set_consent(True)
    state["fail"] = True
    with pytest.raises(sqlite3.OperationalError, match="purge failed"):
        service.set_consent(False)
    service.close()
    state["fail"] = False
    reopened = ArtworkService(tmp_path)
    assert not reopened.consent
    assert reopened.consent_recovery_required
    with pytest.raises(RuntimeError, match="revocation"):
        reopened.set_consent(True)
    reopened.set_consent(False)
    reopened.close()


@pytest.mark.parametrize("failure", ["delete", "commit"])
@pytest.mark.parametrize("change", ["disable", "failed_enable"])
def test_consent_change_purge_error_stays_fail_closed(
    tmp_path, monkeypatch, failure, change
):
    connect = sqlite3.connect
    state = {"fail": False, "purging": False}

    class FaultyConnection(sqlite3.Connection):
        def execute(self, sql, *args):
            if state["fail"] and sql == "DELETE FROM artwork":
                state["purging"] = True
                if failure == "delete":
                    raise sqlite3.OperationalError("purge failed")
            return super().execute(sql, *args)

        def __exit__(self, *args):
            if state["purging"] and failure == "commit":
                state["purging"] = False
                super().__exit__(
                    sqlite3.OperationalError, sqlite3.OperationalError(), None
                )
                raise sqlite3.OperationalError("purge failed")
            state["purging"] = False
            return super().__exit__(*args)

    monkeypatch.setattr(
        "src.artwork.sqlite3.connect",
        lambda *args, **kwargs: connect(*args, **kwargs, factory=FaultyConnection),
    )
    service = ArtworkService(tmp_path)
    service.set_consent(True)
    with connect(tmp_path / "artwork.sqlite3") as connection:
        connection.execute(
            "INSERT INTO artwork VALUES (?, ?, ?, ?)",
            ("synthetic", 9999999999, b"image", "image/png"),
        )
    state["fail"] = True
    with monkeypatch.context() as patch:
        if change == "failed_enable":
            patch.setattr(
                Path, "replace", lambda *args: (_ for _ in ()).throw(OSError("failed"))
            )
        with pytest.raises(sqlite3.OperationalError, match="purge failed") as error:
            service.set_consent(change == "failed_enable")
        if change == "failed_enable":
            assert isinstance(error.value.__context__, OSError)
    assert not service.consent
    assert service.consent_recovery_required
    assert service.fetch_artist("Example").result(timeout=2) is None
    with pytest.raises(RuntimeError, match="revocation"):
        service.set_consent(True)
    service.close()
    state["fail"] = False
    reopened = ArtworkService(tmp_path)
    assert not reopened.consent
    assert reopened.consent_recovery_required
    with connect(tmp_path / "artwork.sqlite3") as connection:
        assert connection.execute("SELECT COUNT(*) FROM artwork").fetchone()[0] == 0
    reopened.set_consent(False)
    reopened.close()


def test_failed_enable_purges_cached_artwork(tmp_path, monkeypatch):
    service = ArtworkService(tmp_path)
    service.set_consent(True)
    with sqlite3.connect(tmp_path / "artwork.sqlite3") as connection:
        connection.execute(
            "INSERT INTO artwork VALUES (?, ?, ?, ?)",
            ("synthetic", 9999999999, b"image", "image/png"),
        )
    with monkeypatch.context() as patch:
        patch.setattr(
            Path, "replace", lambda *args: (_ for _ in ()).throw(OSError("failed"))
        )
        with pytest.raises(OSError, match="failed"):
            service.set_consent(True)
    with sqlite3.connect(tmp_path / "artwork.sqlite3") as connection:
        assert connection.execute("SELECT COUNT(*) FROM artwork").fetchone()[0] == 0
    assert service.consent_recovery_required
    service.set_consent(False)
    service.close()


@pytest.mark.parametrize("sync_failure", ["file", "directory"])
def test_failed_revocation_sync_requires_recovery_after_restart(
    tmp_path, monkeypatch, sync_failure
):
    service = ArtworkService(tmp_path)
    service.set_consent(True)

    with monkeypatch.context() as patch:
        if sync_failure == "file":
            patch.setattr(
                "src.artwork.os.fsync",
                lambda descriptor: (_ for _ in ()).throw(OSError("sync failed")),
            )
        else:
            patch.setattr(
                ArtworkService,
                "_sync_directory",
                lambda self: (_ for _ in ()).throw(OSError("sync failed")),
            )
        with pytest.raises(OSError, match="sync failed"):
            service.set_consent(False)
        assert not service.consent
        assert service.consent_recovery_required
    service.close()
    reopened = ArtworkService(tmp_path)
    assert not reopened.consent
    assert reopened.consent_recovery_required
    reopened.set_consent(False)
    reopened.close()


def test_close_failure_is_visible_and_leaves_recovery_required(tmp_path, monkeypatch):
    service = ArtworkService(tmp_path)
    service.set_consent(True)
    unlink = Path.unlink

    def fail_unlink(path, *args, **kwargs):
        if path.name == "consent-session":
            raise PermissionError("read-only directory")
        return unlink(path, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(Path, "unlink", fail_unlink)
        with pytest.raises(PermissionError, match="read-only directory"):
            service.close()
    reopened = ArtworkService(tmp_path)
    assert not reopened.consent
    assert reopened.consent_recovery_required
    reopened.set_consent(False)
    reopened.close()


def test_failed_repeated_enable_invalidates_queued_and_running_work(
    tmp_path, monkeypatch
):
    started = threading.Event()
    release = threading.Event()
    calls = []

    def open_url(self, request, timeout):
        calls.append(request.full_url)
        started.set()
        assert release.wait(5)
        return Response(b'{"artists": null}', "application/json")

    monkeypatch.setattr("urllib.request.OpenerDirector.open", open_url)
    service = ArtworkService(tmp_path)
    service.set_consent(True)
    first = service.fetch_artist("First")
    assert started.wait(2)
    queued = service.fetch_artist("Queued")
    try:
        with monkeypatch.context() as patch:
            patch.setattr(
                Path, "replace", lambda *args: (_ for _ in ()).throw(OSError("failed"))
            )
            with pytest.raises(OSError):
                service.set_consent(True)
        assert queued.cancelled()
        service.set_consent(False)
        service.set_consent(True)
    finally:
        release.set()
        assert first.result(timeout=2) is None
        service.close()
    assert len(calls) == 1


def test_artist_artwork_is_downloaded_and_reused_after_restart(tmp_path, monkeypatch):
    calls = []
    image = image_bytes()

    def open_url(self, request, timeout):
        calls.append(request.full_url)
        if "search.php" in request.full_url:
            data = {
                "artists": [
                    {
                        "strArtist": "Example Artist",
                        "strArtistThumb": "https://r2.theaudiodb.com/example.png",
                    }
                ]
            }
            return Response(json.dumps(data).encode(), "application/json")
        return Response(image, "image/png")

    monkeypatch.setattr("urllib.request.OpenerDirector.open", open_url)
    monkeypatch.setattr("src.artwork.REQUEST_INTERVAL", 0)
    service = ArtworkService(tmp_path)
    service.set_consent(True)
    result = service.fetch_artist("Example Artist").result(timeout=2)
    assert result.data == image
    assert result.content_type == "image/png"
    service.close()

    service = ArtworkService(tmp_path)
    assert service.fetch_artist("Example Artist").result(timeout=2) == result
    assert len(calls) == 2
    service.close()


def test_revocation_purges_cached_images_even_if_preference_write_fails(
    tmp_path, monkeypatch
):
    calls = []

    def open_url(self, request, timeout):
        calls.append(request.full_url)
        if "search.php" in request.full_url:
            data = {
                "artists": [
                    {
                        "strArtist": "Example",
                        "strArtistThumb": "https://r2.theaudiodb.com/example.png",
                    }
                ]
            }
            return Response(json.dumps(data).encode(), "application/json")
        return Response(image_bytes(), "image/png")

    monkeypatch.setattr("urllib.request.OpenerDirector.open", open_url)
    monkeypatch.setattr("src.artwork.REQUEST_INTERVAL", 0)
    service = ArtworkService(tmp_path)
    service.set_consent(True)
    assert service.fetch_artist("Example").result(timeout=2)
    with monkeypatch.context() as patch:
        patch.setattr(
            Path, "replace", lambda *args: (_ for _ in ()).throw(OSError("failed"))
        )
        with pytest.raises(OSError):
            service.set_consent(False)
    with sqlite3.connect(tmp_path / "artwork.sqlite3") as connection:
        assert connection.execute("SELECT COUNT(*) FROM artwork").fetchone()[0] == 0
    service.set_consent(False)
    service.set_consent(True)
    assert service.fetch_artist("Example").result(timeout=2)
    assert len(calls) == 4
    service.close()


def test_expired_entries_are_deleted_during_normal_use(tmp_path, monkeypatch):
    monkeypatch.setattr(
        "urllib.request.OpenerDirector.open",
        lambda *args, **kwargs: Response(b'{"artists": null}', "application/json"),
    )
    monkeypatch.setattr("src.artwork.REQUEST_INTERVAL", 0)
    monkeypatch.setattr("src.artwork._NEGATIVE_TTL", -1)
    service = ArtworkService(tmp_path)
    service.set_consent(True)
    assert service.fetch_artist("Expired").result(timeout=2) is None
    monkeypatch.setattr("src.artwork._NEGATIVE_TTL", 3600)
    assert service.fetch_artist("Current").result(timeout=2) is None
    with sqlite3.connect(tmp_path / "artwork.sqlite3") as connection:
        assert connection.execute("SELECT COUNT(*) FROM artwork").fetchone()[0] == 1
    service.close()


def test_album_matches_both_artist_and_album_and_caches_misses(tmp_path, monkeypatch):
    calls = []

    def open_url(self, request, timeout):
        calls.append(request.full_url)
        data = {
            "album": [
                {
                    "strArtist": "Other Artist",
                    "strAlbum": "Shared",
                    "strAlbumThumb": "https://r2.theaudiodb.com/wrong.png",
                },
                {
                    "strArtist": "Example Artist",
                    "strAlbum": "Shared",
                    "strAlbumThumb": "https://r2.theaudiodb.com/right.png",
                },
            ]
        }
        if "searchalbum.php" in request.full_url:
            return Response(json.dumps(data).encode(), "application/json")
        assert request.full_url.endswith("right.png")
        return Response(image_bytes(), "image/png")

    monkeypatch.setattr("urllib.request.OpenerDirector.open", open_url)
    monkeypatch.setattr("src.artwork.REQUEST_INTERVAL", 0)
    service = ArtworkService(tmp_path)
    service.set_consent(True)
    assert service.fetch_album("Example Artist", "Shared").result(timeout=2)
    assert service.fetch_album("Missing Artist", "Shared").result(timeout=2) is None
    assert service.fetch_album("Missing Artist", "Shared").result(timeout=2) is None
    assert len(calls) == 3
    service.close()


def test_disabling_consent_stops_queued_and_second_stage_requests(
    tmp_path, monkeypatch
):
    started = threading.Event()
    release = threading.Event()
    calls = []

    class BlockingResponse(Response):
        def read(self, size=-1):
            started.set()
            assert release.wait(2)
            return super().read(size)

    def open_url(self, request, timeout):
        calls.append(request.full_url)
        data = {
            "artists": [
                {
                    "strArtist": "First",
                    "strArtistThumb": "https://r2.theaudiodb.com/image.png",
                }
            ]
        }
        return BlockingResponse(json.dumps(data).encode(), "application/json")

    monkeypatch.setattr("urllib.request.OpenerDirector.open", open_url)
    monkeypatch.setattr("src.artwork.REQUEST_INTERVAL", 0)
    service = ArtworkService(tmp_path)
    service.set_consent(True)
    first = service.fetch_artist("First")
    assert started.wait(2)
    second = service.fetch_artist("Second")
    service.set_consent(False)
    service.set_consent(True)
    release.set()
    assert first.result(timeout=2) is None
    with pytest.raises(CancelledError):
        second.result(timeout=2)
    assert len(calls) == 1
    service.close()


def test_revocation_before_open_rechecks_authorisation(tmp_path, monkeypatch):
    prepared = threading.Event()
    release = threading.Event()
    request_type = urllib.request.Request
    calls = []

    def prepare_request(*args, **kwargs):
        request = request_type(*args, **kwargs)
        prepared.set()
        assert release.wait(5)
        return request

    monkeypatch.setattr("urllib.request.Request", prepare_request)
    monkeypatch.setattr(
        "urllib.request.OpenerDirector.open", lambda *args, **kwargs: calls.append(args)
    )
    service = ArtworkService(tmp_path)
    service.set_consent(True)
    future = service.fetch_artist("Example")
    assert prepared.wait(2)
    try:
        service.set_consent(False)
    finally:
        release.set()
        assert future.result(timeout=2) is None
        service.close()
    assert calls == []


def test_failed_enable_does_not_allow_requests(tmp_path, monkeypatch):
    service = ArtworkService(tmp_path)

    def fail_replace(*args):
        raise OSError("read-only storage")

    with monkeypatch.context() as patch:
        patch.setattr(Path, "replace", fail_replace)
        with pytest.raises(OSError):
            service.set_consent(True)
        assert not service.consent
        assert service.fetch_artist("Example").result(timeout=2) is None
    service.close()
    reopened = ArtworkService(tmp_path)
    assert not reopened.consent
    reopened.close()


def test_requests_are_paced_and_duplicate_requests_are_shared(tmp_path, monkeypatch):
    calls = []
    started = threading.Event()
    release = threading.Event()

    class BlockingResponse(Response):
        def read(self, size=-1):
            started.set()
            assert release.wait(2)
            return super().read(size)

    def open_url(self, request, timeout):
        calls.append(time.monotonic())
        return BlockingResponse(b'{"artists": null}', "application/json")

    monkeypatch.setattr("urllib.request.OpenerDirector.open", open_url)
    monkeypatch.setattr("src.artwork.REQUEST_INTERVAL", 0.08)
    service = ArtworkService(tmp_path)
    service.set_consent(True)
    first = service.fetch_artist("First")
    assert started.wait(2)
    duplicate = service.fetch_artist("First")
    second = service.fetch_artist("Second")
    release.set()
    assert first.result(timeout=2) is None
    assert duplicate.result(timeout=2) is None
    assert second.result(timeout=2) is None
    assert len(calls) == 2
    assert calls[1] - calls[0] >= 0.07
    service.close()


def test_rate_limit_delays_following_work_and_revocation_wakes_worker(
    tmp_path, monkeypatch
):
    calls = []

    def open_url(self, request, timeout):
        calls.append(request.full_url)
        raise urllib.error.HTTPError(request.full_url, 429, "rate limited", {}, None)

    monkeypatch.setattr("urllib.request.OpenerDirector.open", open_url)
    monkeypatch.setattr("src.artwork.REQUEST_INTERVAL", 0)
    service = ArtworkService(tmp_path)
    service.set_consent(True)
    assert service.fetch_artist("First").result(timeout=2) is None
    assert service.fetch_artist("First").result(timeout=2) is None
    queued = service.fetch_artist("Second")
    assert not queued.done()
    service.set_consent(False)
    if queued.cancelled():
        with pytest.raises(CancelledError):
            queued.result(timeout=2)
    else:
        assert queued.result(timeout=2) is None
    assert len(calls) == 1
    service.close()


def test_unsafe_images_and_network_failures_are_cached(tmp_path, monkeypatch):
    calls = []

    def open_url(self, request, timeout):
        calls.append(request.full_url)
        if "Failure" in request.full_url:
            raise urllib.error.URLError("offline")
        data = {
            "artists": [
                {
                    "strArtist": "Unsafe",
                    "strArtistThumb": "https://r2.theaudiodb.com.attacker.test/image.png",
                }
            ]
        }
        return Response(json.dumps(data).encode(), "application/json")

    monkeypatch.setattr("urllib.request.OpenerDirector.open", open_url)
    monkeypatch.setattr("src.artwork.REQUEST_INTERVAL", 0)
    service = ArtworkService(tmp_path)
    service.set_consent(True)
    for name in ("Unsafe", "Failure"):
        assert service.fetch_artist(name).result(timeout=2) is None
        assert service.fetch_artist(name).result(timeout=2) is None
    assert len(calls) == 2
    service.close()


def test_invalid_and_oversized_images_are_rejected(tmp_path, monkeypatch):
    calls = []

    def open_url(self, request, timeout):
        calls.append(request.full_url)
        if "search.php" in request.full_url:
            name = "Large" if "Large" in request.full_url else "Invalid"
            payload = {
                "artists": [
                    {
                        "strArtist": name,
                        "strArtistThumb": f"https://r2.theaudiodb.com/{name}.png",
                    }
                ]
            }
            return Response(json.dumps(payload).encode(), "application/json")
        return Response(
            (
                b"x" * (5 * 1024 * 1024 + 1)
                if "Large" in request.full_url
                else b"not an image"
            ),
            "image/png",
        )

    monkeypatch.setattr("urllib.request.OpenerDirector.open", open_url)
    monkeypatch.setattr("src.artwork.REQUEST_INTERVAL", 0)
    service = ArtworkService(tmp_path)
    service.set_consent(True)
    for name in ("Large", "Invalid"):
        assert service.fetch_artist(name).result(timeout=2) is None
        assert service.fetch_artist(name).result(timeout=2) is None
    assert len(calls) == 4
    service.close()


def test_fetch_does_not_wait_for_a_slow_connection(tmp_path, monkeypatch):
    started = threading.Event()
    release = threading.Event()
    returned = threading.Event()

    def open_url(self, request, timeout):
        started.set()
        assert release.wait(2)
        return Response(b'{"artists": null}', "application/json")

    monkeypatch.setattr("urllib.request.OpenerDirector.open", open_url)
    service = ArtworkService(tmp_path)
    service.set_consent(True)
    first = service.fetch_artist("First")
    assert started.wait(2)
    thread = threading.Thread(
        target=lambda: (service.fetch_artist("Second"), returned.set())
    )
    thread.start()
    try:
        assert returned.wait(1)
    finally:
        release.set()
        thread.join()
        first.result(timeout=2)
        service.close()


def test_temporary_failure_is_retried_after_expiry(tmp_path, monkeypatch):
    calls = []

    def open_url(self, request, timeout):
        calls.append(request.full_url)
        if len(calls) == 1:
            raise urllib.error.URLError("offline")
        return Response(b'{"artists": null}', "application/json")

    monkeypatch.setattr("urllib.request.OpenerDirector.open", open_url)
    monkeypatch.setattr("src.artwork.REQUEST_INTERVAL", 0)
    monkeypatch.setattr("src.artwork._FAILURE_TTL", 0)
    service = ArtworkService(tmp_path)
    service.set_consent(True)
    assert service.fetch_artist("Example").result(timeout=2) is None
    assert service.fetch_artist("Example").result(timeout=2) is None
    assert len(calls) == 2
    service.close()


def test_malformed_search_and_mismatched_image_type_are_safe(tmp_path, monkeypatch):
    calls = []

    def open_url(self, request, timeout):
        calls.append(request.full_url)
        if "Malformed" in request.full_url:
            return Response(b"[]", "application/json")
        if "search.php" in request.full_url:
            payload = {
                "artists": [
                    {
                        "strArtist": "Mismatch",
                        "strArtistThumb": "https://r2.theaudiodb.com/image.png",
                    }
                ]
            }
            return Response(json.dumps(payload).encode(), "application/json")
        return Response(image_bytes(), "image/jpeg")

    monkeypatch.setattr("urllib.request.OpenerDirector.open", open_url)
    monkeypatch.setattr("src.artwork.REQUEST_INTERVAL", 0)
    service = ArtworkService(tmp_path)
    service.set_consent(True)
    for name in ("Malformed", "Mismatch"):
        assert service.fetch_artist(name).result(timeout=2) is None
        assert service.fetch_artist(name).result(timeout=2) is None
    assert len(calls) == 3
    service.close()


def test_deeply_nested_json_is_a_cached_failure(tmp_path, monkeypatch):
    calls = []

    def open_url(self, request, timeout):
        calls.append(request.full_url)
        return Response(b"[" * 20000 + b"0" + b"]" * 20000, "application/json")

    monkeypatch.setattr("urllib.request.OpenerDirector.open", open_url)
    monkeypatch.setattr("src.artwork.REQUEST_INTERVAL", 0)
    service = ArtworkService(tmp_path)
    service.set_consent(True)
    assert service.fetch_artist("Example").result(timeout=2) is None
    assert service.fetch_artist("Example").result(timeout=2) is None
    assert len(calls) == 1
    service.close()


def test_http_error_response_is_closed(tmp_path, monkeypatch):
    body = io.BytesIO(b"rate limited")
    errors = []

    def open_url(self, request, timeout):
        error = urllib.error.HTTPError(request.full_url, 429, "rate limited", {}, body)
        errors.append(error)
        raise error

    monkeypatch.setattr("urllib.request.OpenerDirector.open", open_url)
    service = ArtworkService(tmp_path)
    service.set_consent(True)
    assert service.fetch_artist("Example").result(timeout=2) is None
    assert body.closed
    service.close()


@pytest.mark.parametrize("action", ["disable", "close"])
def test_revocation_and_close_do_not_wait_for_slow_connect(
    tmp_path, monkeypatch, action
):
    started = threading.Event()
    release = threading.Event()
    finished = threading.Event()
    calls = []
    failures = []

    def open_url(self, request, timeout):
        calls.append(request.full_url)
        started.set()
        if not release.wait(5):
            raise TimeoutError("test connection was not released")
        data = {
            "artists": [
                {
                    "strArtist": "First",
                    "strArtistThumb": "https://r2.theaudiodb.com/image.png",
                }
            ]
        }
        return Response(json.dumps(data).encode(), "application/json")

    def revoke_or_close():
        try:
            if action == "disable":
                service.set_consent(False)
            else:
                service.close()
        except Exception as error:
            failures.append(error)
        finally:
            finished.set()

    monkeypatch.setattr("urllib.request.OpenerDirector.open", open_url)
    monkeypatch.setattr("src.artwork.REQUEST_INTERVAL", 0)
    service = ArtworkService(tmp_path)
    service.set_consent(True)
    first = service.fetch_artist("First")
    assert started.wait(2)
    second = service.fetch_artist("Second")
    thread = threading.Thread(target=revoke_or_close)
    thread.start()
    try:
        assert finished.wait(1), "operation blocked on network"
        assert not failures
        if action == "disable":
            service.set_consent(True)
    finally:
        release.set()
        thread.join(timeout=2)
    assert first.result(timeout=2) is None
    if second.cancelled():
        assert action in ("disable", "close")
    else:
        assert second.result(timeout=2) is None
    assert len(calls) == 1
    service.close()


def test_repeated_revocation_cancels_queued_futures(tmp_path, monkeypatch):
    started = threading.Event()
    release = threading.Event()
    calls = []

    def open_url(self, request, timeout):
        calls.append(request.full_url)
        started.set()
        assert release.wait(5)
        return Response(b'{"artists": null}', "application/json")

    monkeypatch.setattr("urllib.request.OpenerDirector.open", open_url)
    monkeypatch.setattr("src.artwork.REQUEST_INTERVAL", 0)
    service = ArtworkService(tmp_path)
    service.set_consent(True)
    first = service.fetch_artist("First")
    assert started.wait(2)
    try:
        for generation in range(3):
            queued = [
                service.fetch_artist(f"Artist {generation}-{i}") for i in range(127)
            ]
            service.set_consent(False)
            assert all(future.cancelled() for future in queued)
            with pytest.raises(CancelledError):
                queued[0].result(timeout=2)
            service.set_consent(True)
    finally:
        release.set()
        assert first.result(timeout=2) is None
        service.close()
    assert len(calls) == 1


def test_cancelled_caller_requests_do_not_allow_unbounded_queue(tmp_path, monkeypatch):
    started = threading.Event()
    release = threading.Event()

    def open_url(self, request, timeout):
        started.set()
        assert release.wait(5)
        return Response(b'{"artists": null}', "application/json")

    monkeypatch.setattr("urllib.request.OpenerDirector.open", open_url)
    service = ArtworkService(tmp_path)
    service.set_consent(True)
    first = service.fetch_artist("First")
    assert started.wait(2)
    try:
        for i in range(128):
            future = service.fetch_artist(f"Artist {i}")
            assert future.cancel()
        overflow = service.fetch_artist("Overflow")
        assert overflow.done()
        assert overflow.result(timeout=2) is None
    finally:
        service.set_consent(False)
        release.set()
        first.result(timeout=2)
        service.close()
