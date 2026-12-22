"""Synthetic tests for shared, request-independent period data."""

import json
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import date

import pandas as pd
import pytest
from dash import Dash, html
from pandas.testing import assert_frame_equal

from src.dashboard.app import DashboardApp
from src.dashboard import period_cache
from src.dashboard.period_cache import PeriodCache
from src.dashboard.tabs import albums, artists, overview, songs
from src.pipeline import period as period_module
from src.pipeline.runner import RunPipeline


def _request(dashboard, output, year, detail=None, period="year"):
    inputs = [
        {"id": "genres-period", "property": "value", "value": period},
        {"id": "genres-year", "property": "value", "value": year},
        {"id": "genres-dates", "property": "start_date", "value": None},
        {"id": "genres-dates", "property": "end_date", "value": None},
    ]
    if detail is not None:
        inputs = [
            {"id": detail[0], "property": "data", "value": detail[1]},
            {
                "id": "overview-render-generation",
                "property": "data",
                "value": {"id": "test", "period": [period, year, None, None]},
            },
        ]
    if output == "albums-results":
        output = "albums-results-data"
        inputs.append(
            {"id": "albums-render-request", "property": "data", "value": "test"}
        )
    prop = "data" if output == "albums-results-data" else "children"
    with dashboard.server.test_client() as client:
        response = client.post(
            "/_dash-update-component",
            json={
                "output": f"{output}.{prop}",
                "outputs": {"id": output, "property": prop},
                "inputs": inputs,
                "state": (
                    [
                        {
                            "id": f"overview-selected-{kind}",
                            "property": "data",
                            "value": None,
                        }
                        for kind in ("artist", "song", "album")
                    ]
                    if output == "overview-content"
                    else []
                ),
                "changedPropIds": ["genres-year.value"],
            },
        )
    assert response.status_code == 200
    return response.get_data(as_text=True)


def test_repeated_period_reuses_derived_data(pipeline_data, monkeypatch):
    calls = []
    original = period_cache.select_period

    def counted(*args, **kwargs):
        calls.append(args[1])
        return original(*args, **kwargs)

    monkeypatch.setattr(period_cache, "select_period", counted)
    cache = PeriodCache(pipeline_data)
    first = cache.select("year", year=2024, start_date="ignored")
    second = cache.select("year", year=2024, end_date="ignored")
    assert calls == ["year"]
    assert first["records"].equals(second["records"])
    assert cache.select("all")["records"] is pipeline_data["records"]
    first["records"] = None
    assert cache.select("year", year=2024)["records"] is not None


def test_normalised_custom_dates_and_lru_eviction(pipeline_data, monkeypatch):
    calls = []
    original = period_cache.select_period

    def counted(*args, **kwargs):
        calls.append((args[1], kwargs.get("year")))
        return original(*args, **kwargs)

    monkeypatch.setattr(period_cache, "select_period", counted)
    cache = PeriodCache(pipeline_data, maxsize=2)
    cache.select("custom", start_date="20240101", end_date="20241231")
    cache.select("custom", year=123, start_date="2024-01-01", end_date="2024-12-31")
    cache.select("year", year=2023)
    cache.select("custom", start_date="2024-01-01", end_date="2024-12-31")
    cache.select("year", year=2024)
    cache.select("year", year=2023)
    assert calls == [("custom", None), ("year", 2023), ("year", 2024), ("year", 2023)]


def test_rolling_recomputes_at_utc_day_turnover(pipeline_data, monkeypatch):
    calls = []
    original = period_cache.select_period

    class Clock:
        current = date(2024, 12, 31)

        @classmethod
        def now(cls, tz):
            assert tz is period_module.timezone.utc
            return pd.Timestamp(cls.current, tz=tz)

    def counted(*args, **kwargs):
        calls.append(kwargs["today"])
        return original(*args, **kwargs)

    monkeypatch.setattr(period_module, "datetime", Clock)
    monkeypatch.setattr(period_cache, "select_period", counted)
    cache = PeriodCache(pipeline_data)
    before = cache.select("rolling", year=2023)
    cache.select("rolling", start_date="ignored")
    Clock.current = date(2025, 1, 1)
    after = cache.select("rolling")
    assert calls == [date(2024, 12, 31), date(2025, 1, 1)]
    assert len(before["valid_plays"]) == 2
    assert len(after["valid_plays"]) == 1


@pytest.mark.parametrize(
    "selection",
    [
        {"period": "custom", "start_date": "2024-03-01", "end_date": "2024-02-29"},
        {"period": "custom", "start_date": [], "end_date": "2024-02-29"},
        {"period": "year", "year": True},
        {"period": "unknown"},
    ],
)
def test_invalid_selections_do_not_evict_or_compute(
    pipeline_data, monkeypatch, selection
):
    calls = []
    original = period_cache.select_period

    def counted(*args, **kwargs):
        calls.append(args[1])
        return original(*args, **kwargs)

    monkeypatch.setattr(period_cache, "select_period", counted)
    cache = PeriodCache(pipeline_data, maxsize=1)
    cache.select("year", year=2024)
    for _ in range(2):
        with pytest.raises(ValueError):
            cache.select(**selection)
    cache.select("year", year=2024)
    assert calls == ["year"]


def test_simultaneous_misses_are_coalesced(pipeline_data, monkeypatch):
    original = period_cache.select_period
    started = threading.Event()
    release = threading.Event()
    calls = []

    def delayed(*args, **kwargs):
        calls.append(args[1])
        started.set()
        assert release.wait(5)
        return original(*args, **kwargs)

    monkeypatch.setattr(period_cache, "select_period", delayed)
    cache = PeriodCache(pipeline_data)
    with ThreadPoolExecutor(max_workers=4) as executor:
        futures = [executor.submit(cache.select, "year", year=2024) for _ in range(4)]
        try:
            assert started.wait(5)
        finally:
            release.set()
        results = [future.result(timeout=10) for future in futures]
    assert calls == ["year"]
    assert all(result["records"] is results[0]["records"] for result in results)


def test_app_callbacks_share_period_without_mutating_frames(history_dir, monkeypatch):
    path = history_dir / "Streaming_History_Audio_2024.json"
    records = json.loads(path.read_text(encoding="utf-8"))
    records.extend(
        {
            **records[3],
            "master_metadata_track_name": f"Extra {index}",
        }
        for index in range(4)
    )
    path.write_text(json.dumps(records), encoding="utf-8")
    pipeline = RunPipeline(history_dir)
    pipeline.run()
    data = pipeline.get_all_data()
    all_snapshots = {
        key: value.copy(deep=True)
        for key, value in data.items()
        if isinstance(value, pd.DataFrame)
    }
    original = period_cache.select_period
    calls = []

    def counted(*args, **kwargs):
        calls.append(kwargs.get("year"))
        return original(*args, **kwargs)

    monkeypatch.setattr(period_cache, "select_period", counted)
    dashboard = DashboardApp(data)
    selected = dashboard._period_cache.select("year", year=2024)
    snapshots = {
        key: value.copy(deep=True)
        for key, value in selected.items()
        if isinstance(value, pd.DataFrame)
    }
    for output, expected in (
        ("overview-content", "Solo"),
        ("artists-results", "Mixer"),
        ("songs-results", "Solo"),
        ("albums-results", "Other"),
    ):
        assert expected in _request(dashboard, output, 2024)
    for output, detail, expected in (
        ("overview-artist-detail", ("overview-selected-artist", "Mixer"), "Mixer"),
        (
            "overview-song-detail",
            ("overview-selected-song", json.dumps(["Solo", "Mixer"])),
            "Solo",
        ),
        (
            "overview-album-detail",
            ("overview-selected-album", json.dumps(["Other", "Mixer"])),
            "Other",
        ),
    ):
        assert expected in _request(dashboard, output, 2024, detail)
    assert calls == [2024]
    for key, expected in snapshots.items():
        assert_frame_equal(selected[key], expected, obj=key)

    for output in (
        "overview-content",
        "artists-results",
        "songs-results",
        "albums-results",
    ):
        _request(dashboard, output, None, period="all")
    assert calls == [2024]
    for key, expected in all_snapshots.items():
        assert_frame_equal(data[key], expected, obj=key)

    other = DashboardApp(data)
    assert "Solo" in _request(other, "songs-results", 2024)
    assert calls == [2024, 2024]


def test_failed_computation_is_not_cached(pipeline_data, monkeypatch):
    original = period_cache.select_period
    calls = []

    def fails_once(*args, **kwargs):
        calls.append(True)
        if len(calls) == 1:
            raise KeyError("timestamp")
        return original(*args, **kwargs)

    monkeypatch.setattr(period_cache, "select_period", fails_once)
    cache = PeriodCache(pipeline_data)
    with pytest.raises(KeyError):
        cache.select("year", year=2024)
    assert not cache.select("year", year=2024)["records"].empty
    assert len(calls) == 2


@pytest.mark.parametrize(
    ("module", "tab_class", "output"),
    [
        (overview, overview.OverviewTab, "overview-content"),
        (artists, artists.ArtistsTab, "artists-results"),
        (songs, songs.SongsTab, "songs-results"),
        (albums, albums.AlbumsTab, "albums-results"),
    ],
)
def test_direct_tabs_use_their_local_selector(
    pipeline_data, monkeypatch, module, tab_class, output
):
    original = module.select_period
    calls = []

    def counted(*args, **kwargs):
        calls.append(kwargs.get("year"))
        return original(*args, **kwargs)

    monkeypatch.setattr(module, "select_period", counted)
    app = Dash(__name__)
    app.layout = html.Div()
    tab_class(pipeline_data).register_callbacks(app)
    _request(app, output, 2024)
    assert calls == [2024]


def test_simultaneous_browser_periods_remain_independent(pipeline_data, monkeypatch):
    original = period_cache.select_period
    calls = []

    def counted(*args, **kwargs):
        calls.append(kwargs.get("year"))
        return original(*args, **kwargs)

    monkeypatch.setattr(period_cache, "select_period", counted)
    dashboard = DashboardApp(pipeline_data)
    with ThreadPoolExecutor(max_workers=4) as executor:
        futures = [
            executor.submit(_request, dashboard, "songs-results", year)
            for year in (2023, 2024, 2023, 2024)
        ]
        results = [future.result(timeout=15) for future in futures]
    assert sorted(calls) == [2023, 2024]
    assert all(
        "Duet" in results[index] and "Solo" not in results[index] for index in (0, 2)
    )
    assert all(
        "Solo" in results[index] and "Duet" not in results[index] for index in (1, 3)
    )
