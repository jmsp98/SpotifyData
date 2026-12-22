"""Synthetic checks of the Overview period callbacks."""

import json
import os
import socket
import threading
from concurrent.futures import ThreadPoolExecutor

import pytest
import pandas as pd

from src.dashboard.app import DashboardApp
from src.dashboard.tabs.overview import OverviewTab
from src.pipeline.period import select_period

_getaddrinfo = socket.getaddrinfo


def _request(client, output, inputs):
    if output in {
        "overview-artist-detail",
        "overview-song-detail",
        "overview-album-detail",
    }:
        inputs = [
            inputs[0],
            {
                "id": "overview-render-generation",
                "property": "data",
                "value": {
                    "id": "test",
                    "period": [entry["value"] for entry in inputs[1:]],
                },
            },
        ]
    response = client.post(
        "/_dash-update-component",
        json={
            "output": f"{output}.children",
            "outputs": {"id": output, "property": "children"},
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
            "changedPropIds": [f"{inputs[0]['id']}.{inputs[0]['property']}"],
        },
    )
    assert response.status_code == 200
    return json.dumps(response.get_json()["response"][output]["children"])


def _selection(period, year=None, start=None, end=None):
    return [
        {"id": "genres-period", "property": "value", "value": period},
        {"id": "genres-year", "property": "value", "value": year},
        {"id": "genres-dates", "property": "start_date", "value": start},
        {"id": "genres-dates", "property": "end_date", "value": end},
    ]


def test_overview_selection_and_details_follow_utc_dates(pipeline_data):
    client = DashboardApp(pipeline_data).server.test_client()
    selected = _selection("custom", start="2023-12-31", end="2023-12-31")
    result = _request(client, "overview-content", selected)
    assert "Duet (feat. Guest)" in result
    assert "Solo" not in result
    assert "Selected period" in result
    assert "All time" in result
    assert '"name": "Last 12 Months"' not in result
    assert "Selected period (UTC)" in result
    assert "whole intervals" in result
    assert "Observed contribution span" in result
    assert "Only silent days inside" in result
    assert "window edges without observations" in result
    assert "not evidence of complete history" in result
    detail = _request(
        client,
        "overview-song-detail",
        [
            {
                "id": "overview-selected-song",
                "property": "data",
                "value": json.dumps(["Duet (feat. Guest)", "Artist A"]),
            }
        ]
        + selected,
    )
    assert "1 plays in selected period" in detail
    assert "all-time" not in detail
    all_time = _request(client, "overview-content", _selection("all"))
    assert "Solo" in all_time
    assert "Last 12 Months" in all_time


def test_clock_copy_explains_consistent_utc_methods(pipeline_data):
    client = DashboardApp(pipeline_data).server.test_client()
    all_time = _request(client, "overview-content", _selection("all"))
    assert "average minutes per UTC hour per calendar day" in all_time
    assert "including skips" in all_time
    assert "whole intervals" in all_time
    assert "not evidence of complete history" in all_time
    assert "not directly comparable" not in all_time

    selected = _request(client, "overview-content", _selection("year", year=2024))
    assert "Selected period (UTC)" in selected
    assert "All Time (UTC)" in selected
    assert "clock comparison unavailable" not in selected


def test_overview_invalid_and_empty_ranges_do_not_show_all_time(pipeline_data):
    client = DashboardApp(pipeline_data).server.test_client()
    invalid = _request(client, "overview-content", _selection("custom"))
    assert "Choose a valid date range" in invalid
    empty = _request(client, "overview-content", _selection("year", year=2022))
    assert "No included records" in empty
    assert "Duet (feat. Guest)" not in empty


@pytest.mark.parametrize("period", ["year", "custom", "unknown"])
def test_invalid_period_clears_detail(pipeline_data, period):
    client = DashboardApp(pipeline_data).server.test_client()
    result = _request(
        client,
        "overview-artist-detail",
        [{"id": "overview-selected-artist", "property": "data", "value": "Mixer"}]
        + _selection(period),
    )
    assert "Solo" not in result


def test_skip_only_period_keeps_listening_time_but_no_play_rankings(history_dir):
    from src.pipeline.runner import RunPipeline

    path = history_dir / "Streaming_History_Audio_2024.json"
    records = json.loads(path.read_text(encoding="utf-8"))
    records[0]["ts"] = "2022-01-01T12:00:00Z"
    path.write_text(json.dumps(records), encoding="utf-8")
    pipeline = RunPipeline(history_dir)
    pipeline.run()
    client = DashboardApp(pipeline.get_all_data()).server.test_client()
    result = _request(client, "overview-content", _selection("year", year=2022))
    assert "No included records" not in result
    assert "Brief" not in result
    assert "Total Listening" in result
    selected = select_period(pipeline.get_all_data(), "year", year=2022)
    assert selected["play_summary"].iloc[0]["total_plays"] == 0
    assert selected["play_summary"].iloc[0]["total_time_hours"] == 0.01
    weekdays = (
        OverviewTab(selected, pipeline.get_all_data())
        ._build_period_patterns()
        .figure.data
    )
    assert weekdays[0].y[5] == pytest.approx(29999 / 3600000)
    assert "Selected period (UTC)" in result


def test_pattern_baselines_use_same_daily_aggregation(history_dir):
    from src.pipeline.runner import RunPipeline

    path = history_dir / "Streaming_History_Audio_2024.json"
    records = json.loads(path.read_text(encoding="utf-8"))
    # Two listening days in January, one in February; one January record is a skip.
    records = [
        {**records[0], "ts": "2024-01-01T10:00:00Z"},
        {**records[1], "ts": "2024-01-03T10:00:00Z", "ms_played": 120000},
        {**records[1], "ts": "2024-02-01T10:00:00Z", "ms_played": 600000},
    ]
    path.write_text(json.dumps(records), encoding="utf-8")
    pipeline = RunPipeline(history_dir)
    pipeline.run()
    data = pipeline.get_all_data()
    selected = select_period(
        data, "custom", start_date="2024-01-01", end_date="2024-01-31"
    )
    tab = OverviewTab(selected, data)
    weekdays = tab._build_period_patterns().figure.data
    assert weekdays[0].y[0] == pytest.approx(29999 / 3600000)
    assert weekdays[0].y[1] == 0
    assert weekdays[1].y[0] == pytest.approx((29999 / 3600000) / 5)
    empty = select_period(data, "year", year=2022)
    empty_tab = OverviewTab(empty, data)
    assert all(
        pd.isna(value) for value in empty_tab._build_period_patterns().figure.data[0].y
    )


def test_all_time_clock_and_weekday_formulas(pipeline_data, monkeypatch):
    from datetime import datetime
    from src.dashboard.tabs import overview

    class FixedClock(datetime):
        @classmethod
        def now(cls, tz=None):
            return cls(2025, 1, 1, tzinfo=tz)

    monkeypatch.setattr(overview, "datetime", FixedClock)
    tab = OverviewTab(pipeline_data)
    clock = tab._build_listening_clock()
    recent = clock.children[0].children.figure.data[0]
    baseline = clock.children[1].children.figure.data[0]
    assert sum(recent.r) == pytest.approx(2)
    assert sum(baseline.r) == pytest.approx(
        (29999 + 30000 + 60000 + 120000) / 60000 / 184
    )
    weekly = tab._build_day_of_week(pipeline_data["listeningpattern_daily"]).figure.data
    daily = pipeline_data["listeningpattern_daily"].copy()
    daily["date"] = pd.to_datetime(daily["date"])
    monday = daily[daily["date"].dt.day_of_week == 0]["hours_listened"].mean()
    assert weekly[1].y[list(weekly[1].x).index("Monday")] == pytest.approx(monday)


def test_all_time_layout_clock_includes_skips(pipeline_data, monkeypatch):
    from datetime import datetime
    from src.dashboard.tabs import overview

    class FixedClock(datetime):
        @classmethod
        def now(cls, tz=None):
            return cls(2024, 12, 30, tzinfo=tz)

    monkeypatch.setattr(overview, "datetime", FixedClock)
    layout = OverviewTab(pipeline_data).get_layout()
    behaviour = next(
        child
        for child in layout.children
        if getattr(child, "aria-labelledby", None) == "overview-behaviour-heading"
    )
    clock = next(
        child
        for child in behaviour.children
        if getattr(child, "children", None)
        and isinstance(child.children, list)
        and len(child.children) == 2
        and all(
            getattr(item, "children", None).__class__.__name__ == "Graph"
            for item in child.children
        )
    )
    assert sum(clock.children[0].children.figure.data[0].r) == pytest.approx(
        (29999 + 30000 + 60000 + 120000) / 60000 / 184
    )


def test_clock_selected_intervals_cross_midnight_and_include_silent_days(history_dir):
    from src.pipeline.runner import RunPipeline

    path = history_dir / "Streaming_History_Audio_2024.json"
    template = json.loads(path.read_text(encoding="utf-8"))[0]
    records = [
        {**template, "ts": "2023-12-31T23:59:50Z", "ms_played": 60000},
        {**template, "ts": "2024-01-01T00:00:10Z", "ms_played": 30000},
        {**template, "ts": "2024-01-03T02:00:00Z", "ms_played": 120000},
        {**template, "ts": "2024-01-04T00:00:10Z", "ms_played": 60000},
    ]
    path.write_text(json.dumps(records), encoding="utf-8")
    pipeline = RunPipeline(history_dir)
    pipeline.run()
    data = pipeline.get_all_data()
    selected = select_period(
        data, "custom", start_date="2024-01-01", end_date="2024-01-03"
    )
    clock = OverviewTab(selected, data)._build_listening_clock()
    selected_trace = clock.children[0].children.figure.data[0]
    baseline = clock.children[1].children.figure.data[0]
    assert selected_trace.r[23] == pytest.approx(20000 / 60000 / 4)
    assert selected_trace.r[0] == pytest.approx(10000 / 60000 / 4)
    assert selected_trace.r[1] == pytest.approx(120000 / 60000 / 4)
    assert sum(selected_trace.r) == pytest.approx(150000 / 60000 / 4)
    assert (
        "2023-12-31 to 2024-01-03"
        in clock.children[0].children.figure.layout.title.text
    )
    assert sum(baseline.r) == pytest.approx(270000 / 60000 / 5)


def test_clock_empty_and_zero_duration_have_distinct_meanings(pipeline_data):
    empty = select_period(pipeline_data, "year", year=2022)
    clock = OverviewTab(empty, pipeline_data)._build_listening_clock()
    assert "No included records" in str(clock.children[0].children)
    empty_all_time = OverviewTab(empty)._build_listening_clock()
    assert all(
        "No included records" in str(item.children) for item in empty_all_time.children
    )
    zeros = pipeline_data["records"].iloc[:1].copy()
    zeros["msPlayed"] = 0
    clock = OverviewTab({**pipeline_data, "records": zeros})._build_listening_clock()
    assert list(clock.children[1].children.figure.data[0].r) == [0] * 24
    assert "1 day)" in clock.children[1].children.figure.layout.title.text


@pytest.mark.parametrize("all_undated", [False, True])
def test_pipeline_malformed_timestamps_never_enter_clock_records(
    history_dir, all_undated
):
    from src.pipeline.runner import RunPipeline

    path = history_dir / "Streaming_History_Audio_2024.json"
    template = json.loads(path.read_text(encoding="utf-8"))[0]
    records = [
        {**template, "ts": "invalid timestamp", "ms_played": 60000},
        {**template, "ts": None, "ms_played": 0},
        {key: value for key, value in template.items() if key != "ts"},
    ]
    if not all_undated:
        records.extend(
            [
                {**template, "ts": "2024-06-10T12:00:00Z", "ms_played": 60000},
                {**template, "ts": "2024-06-12T12:00:00Z", "ms_played": 0},
            ]
        )
    path.write_text(json.dumps(records), encoding="utf-8")
    pipeline = RunPipeline(history_dir)
    pipeline.run()
    data = pipeline.get_all_data()
    assert data["unknown_duration_timestamps"]["timestamp"].isna().sum() == 3
    assert data["records"]["timestamp"].notna().all()
    assert len(data["records"]) == (0 if all_undated else 2)
    clock = OverviewTab(data)._build_listening_clock()
    if not all_undated:
        baseline = clock.children[1].children.figure.data[0]
        assert baseline.r[11] == pytest.approx(1 / 3)
    client = DashboardApp(data).server.test_client()
    result = _request(client, "overview-content", _selection("all"))
    assert "without a usable UTC end date" in result
    if all_undated:
        assert "No included records" in result
    else:
        assert "2024-06-10 to 2024-06-12" in result


def test_clock_excludes_undated_records_without_hiding_invalid_durations(pipeline_data):
    records = pd.DataFrame(
        {
            "timestamp": ["2024-06-10T12:00:00Z", None, "invalid", pd.NaT],
            "msPlayed": [60000, 120000, 30000, 0],
        }
    )
    clock = OverviewTab({**pipeline_data, "records": records})._build_listening_clock()
    baseline = clock.children[1].children.figure
    assert sum(baseline.data[0].r) == pytest.approx(1)
    assert "2024-06-10 to 2024-06-10" in baseline.layout.title.text
    all_undated = OverviewTab(
        {**pipeline_data, "records": records.iloc[1:]}
    )._build_listening_clock()
    assert "No included records" in str(all_undated.children[0].children)
    assert "No dated included records" in str(all_undated.children[1].children)
    zero_and_undated = records.iloc[[0, 1]].copy()
    zero_and_undated.loc[0, "msPlayed"] = 0
    selected = OverviewTab(
        {**pipeline_data, "records": zero_and_undated}, pipeline_data
    )
    zero_clock = selected._build_listening_clock().children[0].children.figure
    assert list(zero_clock.data[0].r) == [0] * 24
    assert "2024-06-10 to 2024-06-10" in zero_clock.layout.title.text
    for invalid_duration in (-1, float("nan"), 3600001):
        records.loc[0, "msPlayed"] = invalid_duration
        with pytest.raises(
            ValueError, match="Hourly allocation requires valid included records"
        ):
            OverviewTab({**pipeline_data, "records": records})._build_listening_clock()


def test_clock_zero_duration_endpoints_and_midnight_spill_extend_span(
    pipeline_data, monkeypatch
):
    from datetime import datetime, timezone
    from src.dashboard.tabs import overview

    class FixedClock(datetime):
        @classmethod
        def now(cls, tz=None):
            assert tz is timezone.utc
            return cls(2024, 1, 5, tzinfo=tz)

    monkeypatch.setattr(overview, "datetime", FixedClock)
    records = pd.DataFrame(
        {
            "timestamp": ["2024-01-01T00:00:10Z", "2024-01-03T10:00:00Z"],
            "msPlayed": [30000, 0],
        }
    )
    clock = OverviewTab({**pipeline_data, "records": records})._build_listening_clock()
    recent = clock.children[0].children.figure.data[0]
    baseline = clock.children[1].children.figure.data[0]
    for trace in (recent, baseline):
        assert trace.r[23] == pytest.approx(20000 / 60000 / 4)
        assert trace.r[0] == pytest.approx(10000 / 60000 / 4)
        assert sum(trace.r) == pytest.approx(30000 / 60000 / 4)
    one_record = OverviewTab(
        {**pipeline_data, "records": records.iloc[:1]}
    )._build_listening_clock()
    assert sum(one_record.children[1].children.figure.data[0].r) == pytest.approx(0.25)


def test_clock_exact_midnight_endpoint_counts_even_when_only_previous_day_allocated(
    pipeline_data, monkeypatch
):
    from datetime import datetime
    from src.dashboard.tabs import overview

    class FixedClock(datetime):
        @classmethod
        def now(cls, tz=None):
            return cls(2024, 1, 2, tzinfo=tz)

    monkeypatch.setattr(overview, "datetime", FixedClock)
    records = pd.DataFrame({"timestamp": ["2024-01-01T00:00:00Z"], "msPlayed": [60000]})
    clock = OverviewTab({**pipeline_data, "records": records})._build_listening_clock()
    for chart in clock.children:
        assert chart.children.figure.data[0].r[23] == pytest.approx(0.5)
        assert "2023-12-31 to 2024-01-01" in chart.children.figure.layout.title.text
        assert "2 days" in chart.children.figure.layout.title.text


def test_clock_sparse_year_uses_contribution_span_not_full_selected_year(history_dir):
    from src.pipeline.runner import RunPipeline

    path = history_dir / "Streaming_History_Audio_2024.json"
    template = json.loads(path.read_text(encoding="utf-8"))[0]
    records = [
        {**template, "ts": "2024-06-10T12:00:00Z", "ms_played": 60000},
        {**template, "ts": "2024-06-12T12:00:00Z", "ms_played": 60000},
        {**template, "ts": "2025-01-01T00:00:10Z", "ms_played": 30000},
    ]
    path.write_text(json.dumps(records), encoding="utf-8")
    pipeline = RunPipeline(history_dir)
    pipeline.run()
    data = pipeline.get_all_data()
    selected = select_period(data, "year", year=2024)
    clock = OverviewTab(selected, data)._build_listening_clock()
    chart = clock.children[0].children.figure
    assert chart.data[0].r[11] == pytest.approx(2 / 3)
    assert sum(chart.data[0].r) == pytest.approx(2 / 3)
    assert "2024-06-10 to 2024-06-12" in chart.layout.title.text
    assert "3 days" in chart.layout.title.text


def test_clock_rolling_selection_uses_utc_dates_and_excludes_future(
    history_dir, monkeypatch
):
    from datetime import datetime
    from src.dashboard.tabs import overview
    from src.pipeline.runner import RunPipeline

    class FixedClock(datetime):
        @classmethod
        def now(cls, tz=None):
            from datetime import timezone

            assert tz is timezone.utc
            return cls(2025, 1, 1, tzinfo=tz)

    monkeypatch.setattr(overview, "datetime", FixedClock)
    path = history_dir / "Streaming_History_Audio_2024.json"
    template = json.loads(path.read_text(encoding="utf-8"))[0]
    records = [
        {**template, "ts": "2024-01-01T23:59:59Z", "ms_played": 60000},
        {**template, "ts": "2024-01-02T01:00:00+01:00", "ms_played": 60000},
        {**template, "ts": "2025-01-01T12:00:00Z", "ms_played": 60000},
        {**template, "ts": "2025-01-02T00:00:00Z", "ms_played": 60000},
    ]
    path.write_text(json.dumps(records), encoding="utf-8")
    pipeline = RunPipeline(history_dir)
    pipeline.run()
    clock = OverviewTab(pipeline.get_all_data())._build_listening_clock()
    recent = clock.children[0].children.figure.data[0]
    baseline = clock.children[1].children.figure.data[0]
    assert recent.r[23] == pytest.approx(1 / 367)
    assert recent.r[11] == pytest.approx(1 / 367)
    assert sum(recent.r) == pytest.approx(2 / 367)
    assert baseline.r[23] == pytest.approx(3 / 368)
    assert baseline.r[11] == pytest.approx(1 / 368)
    assert sum(baseline.r) == pytest.approx(4 / 368)


@pytest.mark.skipif(
    os.environ.get("RUN_BROWSER_TESTS") != "1", reason="Browser test is opt-in"
)
@pytest.mark.parametrize(
    "scenario", ["selection_then_period", "period_then_period", "close"]
)
def test_delayed_detail_cannot_reappear_after_selection_or_period_change(
    pipeline_data, monkeypatch, scenario
):
    from playwright.sync_api import expect, sync_playwright
    from werkzeug.serving import make_server

    def loopback_lookup(host, *args, **kwargs):
        if host not in ("127.0.0.1", "localhost"):
            raise RuntimeError("Network access is disabled during tests")
        return _getaddrinfo(host, *args, **kwargs)

    monkeypatch.setattr(socket, "getaddrinfo", loopback_lookup)

    started = threading.Event()
    release = threading.Event()
    armed = threading.Event()
    delay_lock = threading.Lock()
    if scenario != "period_then_period":
        armed.set()
    original = OverviewTab._build_song_detail

    def delayed_detail(tab, key):
        should_delay = False
        if (
            armed.is_set()
            and json.loads(key) == ["Solo", "Mixer"]
            and "Solo" in tab._data["valid_plays"]["trackName"].values
        ):
            with delay_lock:
                if not started.is_set():
                    started.set()
                    should_delay = True
        if should_delay:
            assert release.wait(30)
        return original(tab, key)

    monkeypatch.setattr(OverviewTab, "_build_song_detail", delayed_detail)
    dashboard = DashboardApp(pipeline_data)
    dashboard._app.renderer = """var renderer = new DashRenderer({
        request_post: (payload, response) => {
            if (payload.output === 'overview-song-detail.children' &&
                payload.inputs.some(input => input.id === 'overview-selected-song' &&
                    input.value && JSON.stringify(JSON.parse(input.value)) ===
                        JSON.stringify(['Solo', 'Mixer'])) &&
                JSON.stringify(response).includes('Solo by Mixer')) {
                window.delayedDetailProcessed = true;
            }
        }
    });"""
    server = make_server("127.0.0.1", 0, dashboard.server, threaded=True)
    dashboard._authorities = {f"127.0.0.1:{server.server_port}"}
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        with socket.socket() as proxy, sync_playwright() as playwright:
            proxy.bind(("127.0.0.1", 0))
            browser = playwright.chromium.launch(
                headless=True,
                args=[
                    "--disable-background-networking",
                    "--disable-quic",
                    f"--proxy-server=http://127.0.0.1:{proxy.getsockname()[1]}",
                    "--proxy-bypass-list=127.0.0.1",
                    "--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1",
                ],
            )
            try:
                page = browser.new_page(service_workers="block")
                page.route(
                    "**/*",
                    lambda route: (
                        route.continue_()
                        if route.request.url.startswith(
                            f"http://127.0.0.1:{server.server_port}/"
                        )
                        else route.abort()
                    ),
                )
                page.goto(f"http://127.0.0.1:{server.server_port}/")
                page.get_by_role("navigation", name="Main navigation").get_by_role(
                    "button", name="Overview", exact=True
                ).click()
                content = page.locator("#overview-content")
                content.get_by_text("Solo - Mixer", exact=True).click()
                if scenario == "period_then_period":
                    expect(page.locator("#overview-song-detail")).to_contain_text(
                        "Solo by Mixer"
                    )
                    armed.set()
                else:
                    for _ in range(100):
                        if started.is_set():
                            break
                        page.wait_for_timeout(100)
                    assert started.is_set()
                close = page.get_by_role("button", name="Close song details")
                if scenario == "close":
                    expect(close).to_be_visible()
                    with page.expect_response(
                        lambda response: (
                            response.request.method == "POST"
                            and '"output":"overview-song-detail.children"'
                            in (response.request.post_data or "")
                            and any(
                                item.get("id") == "overview-selected-song"
                                and item.get("value") is None
                                for item in json.loads(
                                    response.request.post_data or "{}"
                                ).get("inputs", [])
                            )
                        )
                    ) as closed_response:
                        close.click()
                    assert closed_response.value.finished() is None
                    assert closed_response.value.status == 200
                    expect(close).to_be_hidden()
                    expect(page.locator("#overview-song-detail")).to_have_text("")
                    expect(
                        content.get_by_role("button", name="Solo - Mixer")
                    ).to_have_attribute("aria-pressed", "false")
                else:
                    page.locator("#genres-period").click()
                    page.get_by_text("Year", exact=True).click()
                    expect(content).to_contain_text("Selected period")
                    if scenario == "period_then_period":
                        for _ in range(100):
                            if started.is_set():
                                break
                            page.wait_for_timeout(100)
                        assert started.is_set()
                    else:
                        expect(page.locator("#overview-song-detail")).to_contain_text(
                            "Solo by Mixer"
                        )
                    page.locator("#genres-year").click()
                    page.get_by_text("2023", exact=True).click()
                    expect(content).to_contain_text("Selected period")
                    expect(content).not_to_contain_text("Solo")
                    expect(page.locator("#overview-song-detail")).to_contain_text(
                        "No data for this song"
                    )
                    expect(close).to_be_visible()
                page.evaluate(
                    """() => {
                        window.staleDetailSeen = false;
                        window.detailObserver = new MutationObserver(() => {
                            if (document.querySelector('#overview-song-detail')
                                ?.textContent.includes('Solo by Mixer')) {
                                window.staleDetailSeen = true;
                            }
                        });
                        window.detailObserver.observe(
                            document.querySelector('#overview-song-detail'),
                            {childList: true, subtree: true, characterData: true}
                        );
                    }"""
                )
                page.evaluate("window.delayedDetailProcessed = false")
                with page.expect_response(
                    lambda response: (
                        response.request.method == "POST"
                        and '"output":"overview-song-detail.children"'
                        in (response.request.post_data or "")
                        and any(
                            item.get("id") == "overview-selected-song"
                            and json.loads(item.get("value") or "null")
                            == ["Solo", "Mixer"]
                            for item in json.loads(
                                response.request.post_data or "{}"
                            ).get("inputs", [])
                        )
                    )
                ) as delayed_response:
                    release.set()
                assert delayed_response.value.finished() is None
                assert delayed_response.value.status == 200
                assert "Solo by Mixer" in delayed_response.value.text()
                page.wait_for_function(
                    "window.delayedDetailProcessed === true", timeout=5000
                )
                page.evaluate(
                    """() => new Promise(resolve => setTimeout(resolve, 2000))"""
                )
                if scenario == "close":
                    expect(page.locator("#overview-song-detail")).to_have_text("")
                    expect(close).to_be_hidden()
                else:
                    expect(page.locator("#overview-song-detail")).to_contain_text(
                        "No data for this song"
                    )
                assert not page.evaluate("window.staleDetailSeen")
                page.evaluate("window.detailObserver.disconnect()")
                if scenario != "close":
                    close.click()
                    expect(page.locator("#overview-song-detail")).to_have_text("")
            finally:
                release.set()
                browser.close()
    finally:
        server.shutdown()
        thread.join(timeout=10)
        server.server_close()


def test_sessions_and_detail_callbacks_use_their_own_period(pipeline_data):
    dashboard = DashboardApp(pipeline_data)

    def request(year):
        with dashboard.server.test_client() as client:
            selection = _selection("year", year=year)
            content = _request(client, "overview-content", selection)
            artist = _request(
                client,
                "overview-artist-detail",
                [
                    {
                        "id": "overview-selected-artist",
                        "property": "data",
                        "value": "Mixer",
                    }
                ]
                + selection,
            )
            album = _request(
                client,
                "overview-album-detail",
                [
                    {
                        "id": "overview-selected-album",
                        "property": "data",
                        "value": json.dumps(["Other", "Mixer"]),
                    }
                ]
                + selection,
            )
            return content, artist, album

    with ThreadPoolExecutor(max_workers=2) as pool:
        older, newer = list(pool.map(request, [2023, 2024]))
    assert "Solo" not in older[0]
    assert "Solo" in newer[0]
    assert "No data for Mixer" in older[1]
    assert "Solo" in newer[1]
    assert "No data for Other" in older[2]
    assert "Solo" in newer[2]


def test_utc_selection_retains_local_day_at_boundary(pipeline_data):
    client = DashboardApp(pipeline_data).server.test_client()
    result = _request(
        client,
        "overview-content",
        _selection("custom", start="2024-07-01", end="2024-07-01"),
    )
    assert "Solo" in result
    assert "Tuesday 2nd July 2024" in result
    assert "Monday 1st July 2024" in result
    assert "local dates" in result


def test_rolling_period_uses_utc_today(pipeline_data, monkeypatch):
    from datetime import date
    import pandas as pd
    from src.pipeline import period as period_module

    class Clock:
        @classmethod
        def now(cls, tz):
            return pd.Timestamp(date(2024, 12, 31), tz=tz)

    monkeypatch.setattr(period_module, "datetime", Clock)
    client = DashboardApp(pipeline_data).server.test_client()
    result = _request(client, "overview-content", _selection("rolling"))
    assert "Solo" in result
    assert "Duet (feat. Guest)" not in result


def test_song_details_keep_artist_identity_within_selected_period(history_dir):
    from src.pipeline.runner import RunPipeline

    path = history_dir / "Streaming_History_Audio_2024.json"
    records = json.loads(path.read_text(encoding="utf-8"))
    records.append({**records[2], "master_metadata_track_name": "Solo"})
    path.write_text(json.dumps(records), encoding="utf-8")
    pipeline = RunPipeline(history_dir)
    pipeline.run()
    client = DashboardApp(pipeline.get_all_data()).server.test_client()
    selection = _selection("year", year=2024)
    for artist in ("Artist B", "Mixer"):
        detail = _request(
            client,
            "overview-song-detail",
            [
                {
                    "id": "overview-selected-song",
                    "property": "data",
                    "value": json.dumps(["Solo", artist]),
                }
            ]
            + selection,
        )
        assert f"Solo by {artist}" in detail
        assert "1 plays in selected period" in detail
