"""Synthetic checks for the Taste experience view. No real listening history is used."""

import math

import pandas as pd
import pytest

from src.dashboard.experience_taste import _hour_contributors, taste
from src.dashboard.genre_clock import build_genre_clock
from src.pipeline.constants import MAX_PLAY_MS
from src.pipeline.hourly import allocate_hourly_utc


def _records() -> pd.DataFrame:
    """Build unexpanded synthetic records with hand-checked UTC allocations.

    r1 ends Mon 2024-01-01 10:30, 1 min, Indie/Rock, artist A.
    r2 ends Mon 2024-01-01 10:45, 1 min, unclassified, artist A.
    r3 ends Sat 2024-01-06 10:10, 2 min, Indie, artist B.
    r4 ends Tue 2024-01-02 10:15, 45 min, Dance, artist B; 30 min in hour 9, 15 min in hour 10.
    r5 ends 2023-06-01 10:30, 1 min, Indie, artist A.
    r6 has no timestamp and is excluded.
    """
    rows = [
        ("2024-01-01T10:30:00Z", 60000, "A", "T1", ["Indie"], ["Rock"]),
        ("2024-01-01T10:45:00Z", 60000, "A", "T2", [], []),
        ("2024-01-06T10:10:00Z", 120000, "B", "T3", ["Indie"], []),
        ("2024-01-02T10:15:00Z", 2700000, "B", "T4", ["Dance"], []),
        ("2023-06-01T10:30:00Z", 60000, "A", "T5", ["Indie"], []),
        (None, 60000, "C", "T6", ["Indie"], []),
    ]
    return pd.DataFrame(
        {
            "timestamp": [row[0] for row in rows],
            "msPlayed": [row[1] for row in rows],
            "artistName": [row[2] for row in rows],
            "trackName": [row[3] for row in rows],
            "genres": [row[4] for row in rows],
            "styles": [row[5] for row in rows],
        }
    )


@pytest.fixture
def data() -> dict:
    return {"records": _records()}


def _hour(result: dict, which: str, hour: int) -> dict:
    return result[which]["hours"][hour]


def test_label_share_uses_all_listening_as_denominator(data: dict) -> None:
    result = taste(
        data, {"year": "2024", "label": "Indie", "labelType": "genres", "hour": "10"}
    )

    hour10 = _hour(result, "profile", 10)
    assert hour10["labelMinutes"] == pytest.approx(
        3.0 + 0.0 + 1.0 * 0
    )  # Indie: r1 + r3 (r5 is 2023)
    assert hour10["allMinutes"] == pytest.approx(19.0)
    assert hour10["share"] == pytest.approx(3.0 / 19.0)
    assert result["included"] == 5
    assert result["exclusions"]["missingTimestamp"] == 1


def test_hour_without_listening_has_null_share(data: dict) -> None:
    result = taste(data, {"label": "Indie", "labelType": "genres"})

    assert _hour(result, "profile", 11)["allMinutes"] == 0
    assert _hour(result, "profile", 11)["share"] is None


def test_hour_with_only_other_listening_has_zero_share(data: dict) -> None:
    result = taste(data, {"label": "Indie", "labelType": "genres"})

    assert _hour(result, "profile", 9)["allMinutes"] == pytest.approx(30.0)
    assert _hour(result, "profile", 9)["share"] == 0.0


def test_spanning_record_splits_across_hours_with_exact_minutes(data: dict) -> None:
    result = taste(data, {"label": "Dance", "labelType": "genres", "hour": "9"})

    assert _hour(result, "profile", 9)["labelMinutes"] == pytest.approx(30.0)
    assert _hour(result, "profile", 10)["labelMinutes"] == pytest.approx(15.0)
    assert result["hour"]["songs"] == [
        {
            "kind": "song",
            "artist": "B",
            "track": "T4",
            "minutes": pytest.approx(30.0),
            "plays": 1,
        }
    ]


def test_contributors_sum_exactly_to_selected_hour_minutes(data: dict) -> None:
    for days in ("all", "weekday", "weekend"):
        result = taste(
            data,
            {"label": "Indie", "labelType": "genres", "hour": "10", "days": days},
        )
        songs = result["hour"]["songs"]
        assert sum(song["minutes"] for song in songs) == pytest.approx(
            result["hour"]["labelMinutes"]
        )


def test_contributor_song_shape_is_standard(data: dict) -> None:
    result = taste(
        data, {"year": "2024", "label": "Indie", "labelType": "genres", "hour": "10"}
    )

    songs = result["hour"]["songs"]
    assert [(song["artist"], song["track"]) for song in songs] == [
        ("B", "T3"),
        ("A", "T1"),
    ]
    assert songs[0] == {
        "kind": "song",
        "artist": "B",
        "track": "T3",
        "minutes": pytest.approx(2.0),
        "plays": 1,
    }
    assert set(songs[0]) == {"kind", "artist", "track", "minutes", "plays"}


def test_weekday_and_weekend_filters_use_allocated_dates(data: dict) -> None:
    base = {"year": "2024", "label": "Indie", "labelType": "genres", "hour": "10"}
    weekday = taste(data, {**base, "days": "weekday"})
    weekend = taste(data, {**base, "days": "weekend"})

    # 2024-01-01 (Mon) and 2024-01-02 (Tue) are weekdays; 2024-01-06 (Sat) is weekend.
    assert _hour(weekday, "profile", 10)["labelMinutes"] == pytest.approx(1.0)
    assert _hour(weekday, "profile", 10)["allMinutes"] == pytest.approx(17.0)
    assert _hour(weekend, "profile", 10)["labelMinutes"] == pytest.approx(2.0)
    assert _hour(weekend, "profile", 10)["allMinutes"] == pytest.approx(2.0)


def test_year_and_compare_profiles_use_utc_end_years(data: dict) -> None:
    result = taste(
        data,
        {"year": "2024", "compare": "2023", "label": "Indie", "labelType": "genres"},
    )

    assert result["profile"]["year"] == 2024
    assert result["compare"]["year"] == 2023
    assert _hour(result, "compare", 10)["labelMinutes"] == pytest.approx(1.0)
    assert _hour(result, "profile", 10)["labelMinutes"] == pytest.approx(3.0)
    assert result["options"]["years"] == [2023, 2024]


def test_month_scopes_by_utc_record_end(data: dict) -> None:
    result = taste(
        data,
        {"year": "2024", "month": "2024-01", "label": "Indie", "labelType": "genres"},
    )

    assert result["selection"]["month"] == "2024-01"
    assert _hour(result, "profile", 10)["allMinutes"] == pytest.approx(19.0)
    assert "2024-01" in result["options"]["months"]


def test_mode_days_breaks_selected_hour_by_allocated_date(data: dict) -> None:
    result = taste(
        data,
        {"label": "Indie", "labelType": "genres", "hour": "10", "mode": "days"},
    )

    days = {row["date"]: row for row in result["hour"]["days"]}
    assert days["2024-01-01"]["labelMinutes"] == pytest.approx(1.0)
    assert days["2024-01-01"]["share"] == pytest.approx(0.5)
    assert days["2024-01-06"]["share"] == pytest.approx(1.0)
    assert days["2024-01-02"]["allMinutes"] == pytest.approx(15.0)
    assert days["2024-01-02"]["share"] == 0.0


def test_matches_genre_clock_hourly_totals(data: dict) -> None:
    result = taste(data, {"label": "Indie", "labelType": "genres"})
    clock = build_genre_clock(_records().iloc[:5], "genres", "Indie")

    for hour in range(24):
        expected = clock.hours.loc[hour]
        actual = result["profile"]["hours"][hour]
        assert actual["labelMinutes"] == pytest.approx(expected["selected_minutes"])
        assert actual["allMinutes"] == pytest.approx(expected["all_minutes"])
        if math.isnan(expected["share"]):
            assert actual["share"] is None
        else:
            assert actual["share"] == pytest.approx(expected["share"])


def test_style_labels_are_selected_with_label_type(data: dict) -> None:
    result = taste(data, {"label": "Rock", "labelType": "styles"})

    assert result["selection"]["labelType"] == "styles"
    assert _hour(result, "profile", 10)["labelMinutes"] == pytest.approx(1.0)


def test_default_label_is_all_classified_genres(data: dict) -> None:
    result = taste(data, {})

    assert result["selection"]["label"] == "__all_classified__"
    assert result["selection"]["labelType"] == "genres"
    assert result["selection"]["days"] == "all"
    assert result["selection"]["mode"] == "years"
    assert result["hour"] is None


def test_unavailable_label_is_rejected(data: dict) -> None:
    with pytest.raises(ValueError, match="label"):
        taste(data, {"label": "Nope", "labelType": "genres"})


@pytest.mark.parametrize(
    "params",
    [
        {"year": "20x4"},
        {"hour": "24"},
        {"hour": "-1"},
        {"labelType": "tags"},
        {"days": "monday"},
        {"mode": "weeks"},
        {"month": "2024-13"},
        {"year": "2024", "month": "2023-06"},
        {"compare": "2023"},
        {"year": "2024", "compare": "2024"},
        {"year": "2024", "compare": "2023", "month": "2024-01"},
        {"mode": "days"},
    ],
)
def test_malformed_or_inconsistent_params_are_rejected(
    data: dict, params: dict
) -> None:
    with pytest.raises(ValueError):
        taste(data, params)


def test_blank_optional_params_are_treated_as_absent(data: dict) -> None:
    result = taste(data, {"year": "", "compare": " ", "hour": "", "label": ""})

    assert result["selection"]["year"] is None
    assert result["selection"]["compare"] is None
    assert result["selection"]["hour"] is None
    assert result["selection"]["label"] == "__all_classified__"


def test_empty_records_return_notice_and_zero_profile() -> None:
    result = taste({"records": pd.DataFrame()}, {"hour": "3"})

    assert result["options"]["years"] == []
    assert result["profile"]["labelMinutes"] == 0
    assert result["hour"]["songs"] == []
    assert result["notice"]


def test_evolution_counts_each_record_once_by_utc_end_year(data: dict) -> None:
    result = taste(data, {"label": "Indie", "labelType": "genres"})

    rows = {row["year"]: row for row in result["evolution"]}
    assert set(rows) == {2023, 2024}
    # 2023: r5 only. Labelled, so unlabelled is zero.
    assert rows[2023]["labelMinutes"] == pytest.approx(1.0)
    assert rows[2023]["allMinutes"] == pytest.approx(1.0)
    assert rows[2023]["unlabelledMinutes"] == pytest.approx(0.0)
    assert rows[2023]["share"] == pytest.approx(1.0)
    # 2024: r1 + r3 are Indie (3 min); r2 is unlabelled (1 min); r4 is Dance (45 min).
    assert rows[2024]["labelMinutes"] == pytest.approx(3.0)
    assert rows[2024]["allMinutes"] == pytest.approx(49.0)
    assert rows[2024]["unlabelledMinutes"] == pytest.approx(1.0)
    assert rows[2024]["share"] == pytest.approx(3.0 / 49.0)


def test_evolution_distinguishes_more_minutes_from_a_growing_share() -> None:
    records = pd.DataFrame(
        {
            "timestamp": ["2023-06-01T10:00:00Z"] * 2 + ["2024-06-01T10:00:00Z"] * 2,
            "msPlayed": [1_200_000, 1_200_000, 3_600_000, 3_600_000],
            "artistName": ["A", "B", "A", "B"],
            "trackName": ["One", "Two", "One", "Two"],
            "genres": [["Rock", "Pop"], [], ["Rock", "Pop"], []],
        }
    )

    rows = taste({"records": records}, {"label": "Rock"})["evolution"]

    assert [row["labelMinutes"] for row in rows] == [20, 60]
    assert [row["share"] for row in rows] == [0.5, 0.5]
    assert [row["unlabelledMinutes"] for row in rows] == [20, 60]


def test_evolution_ignores_hour_days_and_month_filters(data: dict) -> None:
    plain = taste(data, {"label": "Indie", "labelType": "genres"})
    filtered = taste(
        data,
        {
            "label": "Indie",
            "labelType": "genres",
            "year": "2024",
            "hour": "10",
            "days": "weekend",
            "month": "2024-01",
        },
    )

    assert filtered["evolution"] == plain["evolution"]


def test_evolution_counts_interval_crossing_new_year_once() -> None:
    records = pd.DataFrame(
        {
            "timestamp": ["2024-01-01T00:30:00Z"],
            "msPlayed": [3600000],
            "artistName": ["A"],
            "trackName": ["T"],
            "genres": [["Indie"]],
            "styles": [[]],
        }
    )

    result = taste({"records": records}, {"label": "Indie", "labelType": "genres"})

    assert result["evolution"] == [
        {
            "year": 2024,
            "labelMinutes": pytest.approx(60.0),
            "allMinutes": pytest.approx(60.0),
            "unlabelledMinutes": pytest.approx(0.0),
            "share": pytest.approx(1.0),
        }
    ]


def test_unlabelled_minutes_are_reported_separately_from_label_absence(
    data: dict,
) -> None:
    result = taste(
        data, {"year": "2024", "label": "Indie", "labelType": "genres", "hour": "10"}
    )

    assert result["profile"]["unlabelledMinutes"] == pytest.approx(1.0 + 0.0)  # r2 only
    assert _hour(result, "profile", 10)["unlabelledMinutes"] == pytest.approx(1.0)
    assert _hour(result, "profile", 9)["unlabelledMinutes"] == pytest.approx(0.0)
    assert result["hour"]["unlabelledMinutes"] == pytest.approx(1.0)


def test_evolution_is_empty_without_usable_records() -> None:
    result = taste({"records": pd.DataFrame()}, {})

    assert result["evolution"] == []


def _reference_hour_contributors(
    selected: pd.DataFrame, hour: int, days: str
) -> list[dict]:
    """Per-record allocate_hourly_utc oracle for the contributor list (test only).

    :param selected: Usable records for the selected label within the scope
    :param hour: UTC hour from 0 to 23
    :param days: all, weekday or weekend
    :return: Song dictionaries sorted by minutes, descending
    """
    next_hour = (hour + 1) % 24
    candidates = selected.loc[selected["_end"].dt.hour.isin([hour, next_hour])]
    totals: dict[tuple[str, str], list[float]] = {}
    for position in range(len(candidates)):
        row = candidates.iloc[[position]]
        bins = allocate_hourly_utc(row)
        bins = bins.loc[bins["hour"].eq(hour)] if not bins.empty else bins
        if bins.empty:
            continue
        weekday = pd.to_datetime(bins["date"]).dt.day_of_week
        keep = {
            "all": weekday.notna(),
            "weekday": weekday.lt(5),
            "weekend": weekday.ge(5),
        }[days]
        milliseconds = float(bins.loc[keep, "listening_ms"].sum())
        if milliseconds <= 0:
            continue
        artist = row["artistName"].iloc[0]
        track = row["trackName"].iloc[0]
        key = (
            str(artist) if pd.notna(artist) else "Unknown artist",
            str(track) if pd.notna(track) else "Unknown track",
        )
        entry = totals.setdefault(key, [0.0, 0])
        entry[0] += milliseconds / 60000
        entry[1] += 1
    songs = [
        {"kind": "song", "artist": a, "track": t, "minutes": m, "plays": p}
        for (a, t), (m, p) in totals.items()
    ]
    return sorted(songs, key=lambda s: (-s["minutes"], s["artist"], s["track"]))


def _as_selected(rows: list[tuple]) -> pd.DataFrame:
    """Build usable records with the _end column taste() adds.

    :param rows: (timestamp, msPlayed, artistName, trackName) tuples
    :return: Frame with timestamp, msPlayed, artistName, trackName and _end
    """
    frame = pd.DataFrame(
        rows, columns=["timestamp", "msPlayed", "artistName", "trackName"]
    )
    frame["_end"] = pd.to_datetime(frame["timestamp"], utc=True, format="mixed")
    return frame


EDGE_ROWS = [
    # Exact hour boundary end: whole duration falls in the previous hour.
    ("2024-03-04T11:00:00Z", 3600000, "A", "boundary-hour-end"),
    # Exact hour start end: nothing in the previous hour.
    ("2024-03-04T10:00:00Z", 60000, "A", "boundary-hour-start"),
    # Zero duration: no interval, must not count as a play.
    ("2024-03-04T10:30:00Z", 0, "B", "zero"),
    # Fractional milliseconds within the hour, split across two hours.
    ("2024-03-04T10:00:00.250Z", 1500.5, "C", "fraction-a"),
    ("2024-03-04T11:00:00.0005Z", 1200.75, "C", "fraction-b"),
    # Sub-millisecond end offsets (nanosecond precision) at the split.
    ("2024-03-04T10:59:59.9999995Z", 2000, "D", "nanos"),
    # Exact maximum duration, ending just after the hour starts.
    ("2024-03-04T12:00:01Z", MAX_PLAY_MS, "E", "max-duration"),
    # Midnight crossing: Monday 00:10 splits into Sunday 23:xx.
    ("2024-03-04T00:10:00Z", 1200000, "F", "midnight"),
    # Saturday 23:50 ending: hour 0 is Sunday, weekend side of the split.
    ("2024-03-09T00:20:00Z", 1800000, "G", "weekend-split"),
    # Aware timestamp with a UTC offset, converted to UTC before splitting.
    ("2024-03-04T12:15:00+02:00", 1200000, "H", "offset"),
    # Missing artist and track names use the Unknown labels.
    ("2024-03-04T10:20:00Z", 600000, None, None),
    # Duplicate play of the same song is summed and counted as two plays.
    ("2024-03-04T10:40:00Z", 90000, "A", "boundary-hour-start"),
]


def _assert_same_songs(actual: list[dict], expected: list[dict]) -> None:
    """Compare contributor lists by identity and plays, with approximate minutes.

    :param actual: Contributors from _hour_contributors
    :param expected: Contributors from the per-record reference
    """
    assert [(s["artist"], s["track"], s["plays"]) for s in actual] == [
        (s["artist"], s["track"], s["plays"]) for s in expected
    ]
    for got, want in zip(actual, expected):
        assert set(got) == {"kind", "artist", "track", "minutes", "plays"}
        assert got["minutes"] == pytest.approx(want["minutes"])


@pytest.mark.parametrize("hour", range(24))
@pytest.mark.parametrize("days", ["all", "weekday", "weekend"])
def test_hour_contributors_match_per_record_reference_on_edge_cases(
    hour: int, days: str
) -> None:
    selected = _as_selected(EDGE_ROWS)

    _assert_same_songs(
        _hour_contributors(selected, hour, days),
        _reference_hour_contributors(selected, hour, days),
    )


def test_hour_contributors_edge_case_values_are_hand_checked() -> None:
    selected = _as_selected(EDGE_ROWS)

    songs = {
        (song["artist"], song["track"]): song
        for song in _hour_contributors(selected, 10, "all")
    }
    # 11:00:00 end with 60 min: all of it sits in hour 10.
    assert songs[("A", "boundary-hour-end")]["minutes"] == pytest.approx(60.0)
    # 10:00:00 end: nothing in hour 10, the 1 min goes to hour 9. Only the
    # 10:40 duplicate (90 s) counts here.
    assert songs[("A", "boundary-hour-start")]["minutes"] == pytest.approx(1.5)
    assert songs[("A", "boundary-hour-start")]["plays"] == 1
    # 10:15 UTC end (+02:00 offset) with 20 min: 15 min in hour 10, 5 in hour 9.
    assert songs[("H", "offset")]["minutes"] == pytest.approx(15.0)
    # Zero duration never counts.
    assert ("B", "zero") not in songs
    # Missing names use the Unknown labels.
    assert songs[("Unknown artist", "Unknown track")]["minutes"] == pytest.approx(10.0)


def test_hour_contributors_split_nanosecond_and_midnight_records() -> None:
    selected = _as_selected(EDGE_ROWS)

    for hour in (9, 10, 11, 23, 0):
        _assert_same_songs(
            _hour_contributors(selected, hour, "all"),
            _reference_hour_contributors(selected, hour, "all"),
        )


def test_hour_contributors_are_empty_for_no_records_or_no_match() -> None:
    assert _hour_contributors(_as_selected([]), 5, "all") == []
    selected = _as_selected([("2024-03-04T10:30:00Z", 60000, "A", "T")])
    assert _hour_contributors(selected, 3, "all") == []


def _overlap_records() -> pd.DataFrame:
    """Build synthetic records where genres and styles overlap across genres.

    o1 2024-05-01 12:30, 10 min, genres Rock, styles Pop Rock, artist X, track a.
    o2 2024-05-01 13:30, 4 min, genres Pop, styles Pop Rock, artist Y, track b.
    o3 2024-05-02 12:30, 6 min, genres Rock, styles Grunge, artist X, track c.
    o4 2024-05-02 13:30, 2 min, genres Rock, styles Pop Rock, artist X, track a.
    o5 2024-05-03 12:30, 3 min, no labels, artist Z, track d.

    Each record ends mid-hour so it sits wholly inside one UTC hour. Pop Rock
    appears under both Rock and Pop, so its scoped numbers differ by genre.
    """
    rows = [
        ("2024-05-01T12:30:00Z", 600000, "X", "a", ["Rock"], ["Pop Rock"]),
        ("2024-05-01T13:30:00Z", 240000, "Y", "b", ["Pop"], ["Pop Rock"]),
        ("2024-05-02T12:30:00Z", 360000, "X", "c", ["Rock"], ["Grunge"]),
        ("2024-05-02T13:30:00Z", 120000, "X", "a", ["Rock"], ["Pop Rock"]),
        ("2024-05-03T12:30:00Z", 180000, "Z", "d", [], []),
    ]
    return pd.DataFrame(
        {
            "timestamp": [row[0] for row in rows],
            "msPlayed": [row[1] for row in rows],
            "artistName": [row[2] for row in rows],
            "trackName": [row[3] for row in rows],
            "genres": [row[4] for row in rows],
            "styles": [row[5] for row in rows],
        }
    )


def test_browse_defaults_to_latest_year_with_unlabelled_denominator(
    data: dict,
) -> None:
    browse = taste(data, {})["browse"]

    assert browse["year"] == 2024
    assert browse["allMinutes"] == pytest.approx(49.0)
    assert browse["classifiedMinutes"] == pytest.approx(48.0)
    assert [item["label"] for item in browse["genres"]] == ["Dance", "Indie"]
    assert browse["genres"][0]["minutes"] == pytest.approx(45.0)
    assert browse["genres"][0]["share"] == pytest.approx(45 / 49)
    assert browse["genres"][1]["minutes"] == pytest.approx(3.0)
    assert browse["genres"][1]["share"] == pytest.approx(3 / 49)
    assert browse["styles"] == [
        {"label": "Rock", "minutes": pytest.approx(1.0), "share": pytest.approx(1 / 49)}
    ]


def test_genre_estimates_are_reported_without_removing_them_from_coverage(
    data: dict,
) -> None:
    records = data["records"].copy()
    records["genreSource"] = [
        "artist_estimate" if labels == ["Dance"] else None
        for labels in records["genres"]
    ]
    browse = taste({"records": records}, {"year": "2024"})["browse"]
    assert browse["classifiedMinutes"] == pytest.approx(48.0)
    assert browse["estimatedGenreMinutes"] == pytest.approx(45.0)


def test_browse_year_param_selects_window_and_matches_profile_total(
    data: dict,
) -> None:
    browse = taste(data, {"year": "2023", "label": "Indie", "labelType": "genres"})[
        "browse"
    ]
    full = taste(data, {"year": "2024", "label": "Indie", "labelType": "genres"})

    assert browse["year"] == 2023
    assert browse["allMinutes"] == pytest.approx(1.0)
    assert browse["genres"] == [
        {"label": "Indie", "minutes": pytest.approx(1.0), "share": pytest.approx(1.0)}
    ]
    assert full["browse"]["allMinutes"] == pytest.approx(full["profile"]["allMinutes"])


def test_browse_ties_are_ordered_by_label_name() -> None:
    records = pd.DataFrame(
        {
            "timestamp": ["2024-05-01T12:00:00Z", "2024-05-01T13:00:00Z"],
            "msPlayed": [60000, 60000],
            "artistName": ["A", "B"],
            "trackName": ["t", "u"],
            "genres": [["Soul"], ["Blues"]],
            "styles": [[], []],
        }
    )

    browse = taste({"records": records}, {})["browse"]

    assert [item["label"] for item in browse["genres"]] == ["Blues", "Soul"]


def test_browse_styles_under_genre_are_limited_to_that_genre() -> None:
    result = taste(
        {"records": _overlap_records()},
        {"year": "2024", "label": "Rock", "labelType": "genres"},
    )

    styles = {item["label"]: item for item in result["browse"]["styles"]}
    # Pop Rock from the Pop record (o2) must not leak into the Rock browse.
    assert styles["Pop Rock"]["minutes"] == pytest.approx(12.0)
    assert styles["Grunge"]["minutes"] == pytest.approx(6.0)
    assert "Pop" not in styles
    # Denominator stays all listening in the year, including the unlabelled record.
    assert styles["Pop Rock"]["share"] == pytest.approx(12 / 25)
    assert result["browse"]["allMinutes"] == pytest.approx(25.0)


def test_style_genre_intersection_narrows_numerator_not_denominator() -> None:
    result = taste(
        {"records": _overlap_records()},
        {
            "year": "2024",
            "label": "Pop Rock",
            "labelType": "styles",
            "genre": "Rock",
            "hour": "12",
        },
    )

    assert result["selection"]["genre"] == "Rock"
    assert result["profile"]["labelMinutes"] == pytest.approx(12.0)
    assert result["profile"]["allMinutes"] == pytest.approx(25.0)
    assert _hour(result, "profile", 12)["labelMinutes"] == pytest.approx(10.0)
    assert _hour(result, "profile", 12)["allMinutes"] == pytest.approx(19.0)
    assert _hour(result, "profile", 12)["share"] == pytest.approx(10 / 19)
    assert result["hour"]["songs"] == [
        {
            "kind": "song",
            "artist": "X",
            "track": "a",
            "minutes": pytest.approx(10.0),
            "plays": 1,
        }
    ]
    evolution = {row["year"]: row for row in result["evolution"]}
    assert evolution[2024]["labelMinutes"] == pytest.approx(12.0)
    assert evolution[2024]["allMinutes"] == pytest.approx(25.0)


def test_style_genre_intersection_evidence_is_scoped_to_genre() -> None:
    unscoped = taste(
        {"records": _overlap_records()},
        {"year": "2024", "label": "Pop Rock", "labelType": "styles"},
    )
    scoped = taste(
        {"records": _overlap_records()},
        {"year": "2024", "label": "Pop Rock", "labelType": "styles", "genre": "Rock"},
    )

    assert unscoped["profile"]["labelMinutes"] == pytest.approx(16.0)
    assert scoped["profile"]["labelMinutes"] == pytest.approx(12.0)
    assert scoped["profile"]["allMinutes"] == unscoped["profile"]["allMinutes"]
    assert [(s["artist"], s["track"]) for s in scoped["browse"]["songs"]] == [
        ("X", "a")
    ]
    assert scoped["browse"]["songs"][0]["minutes"] == pytest.approx(12.0)
    assert scoped["browse"]["songs"][0]["plays"] == 2
    assert scoped["browse"]["allMinutes"] == pytest.approx(25.0)


def test_style_browse_uses_genre_request_for_styles_type() -> None:
    result = taste(
        {"records": _overlap_records()},
        {
            "year": "2024",
            "label": "__all_classified__",
            "labelType": "styles",
            "genre": "Pop",
        },
    )

    assert [item["label"] for item in result["browse"]["styles"]] == ["Pop Rock"]
    assert result["browse"]["styles"][0]["minutes"] == pytest.approx(4.0)


def test_genre_request_must_be_present_for_styles() -> None:
    with pytest.raises(ValueError, match="genre"):
        taste(
            {"records": _overlap_records()},
            {"label": "Pop Rock", "labelType": "styles", "genre": "Jazz"},
        )


def test_genre_request_is_ignored_for_genres_type() -> None:
    result = taste(
        {"records": _overlap_records()},
        {"year": "2024", "label": "Rock", "labelType": "genres", "genre": "Pop"},
    )

    assert result["selection"]["genre"] is None
    assert result["profile"]["labelMinutes"] == pytest.approx(18.0)


def test_ambiguous_co_tags_do_not_form_a_global_taxonomy() -> None:
    result = taste(
        {"records": _overlap_records()},
        {"year": "2024", "label": "Pop", "labelType": "genres"},
    )

    # Pop Rock is only carried by the Pop record in the Pop browse window.
    assert [item["label"] for item in result["browse"]["styles"]] == ["Pop Rock"]
    assert result["browse"]["styles"][0]["minutes"] == pytest.approx(4.0)
    assert result["browse"]["genres"][0]["label"] == "Rock"


def test_browse_songs_are_top_ten_same_window_contributors() -> None:
    rows = [
        (
            f"2024-06-{day:02d}T12:00:00Z",
            day * 60000,
            "A",
            f"t{day:02d}",
            ["Folk"],
            [],
        )
        for day in range(1, 13)
    ]
    records = pd.DataFrame(
        {
            "timestamp": [row[0] for row in rows],
            "msPlayed": [row[1] for row in rows],
            "artistName": [row[2] for row in rows],
            "trackName": [row[3] for row in rows],
            "genres": [row[4] for row in rows],
            "styles": [row[5] for row in rows],
        }
    )

    songs = taste({"records": records}, {"label": "Folk", "labelType": "genres"})[
        "browse"
    ]["songs"]

    assert len(songs) == 10
    assert songs[0]["track"] == "t12"
    assert songs[0]["minutes"] == pytest.approx(12.0)
    assert set(songs[0]) == {"kind", "artist", "track", "minutes", "plays"}
    minutes = [song["minutes"] for song in songs]
    assert minutes == sorted(minutes, reverse=True)


def test_browse_is_empty_without_usable_records() -> None:
    browse = taste({"records": pd.DataFrame()}, {})["browse"]

    assert browse["year"] is None
    assert browse["allMinutes"] == 0
    assert browse["classifiedMinutes"] == 0
    assert browse["genres"] == []
    assert browse["styles"] == []
    assert browse["songs"] == []
