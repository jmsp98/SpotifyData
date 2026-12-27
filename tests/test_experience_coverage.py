"""Synthetic checks for genre and style coverage. No real listening history is used."""

import copy
import json

import pandas as pd
import pytest

from src.dashboard.experience_coverage import coverage
from src.pipeline.constants import MAX_PLAY_MS, MIN_PLAY_MS

MINUTE = 60000


def _row(
    timestamp: str | None,
    ms: float,
    artist: str | None = "A",
    track: str | None = "T",
    album: str | None = "Al",
    genres: list[str] | None = None,
    styles: list[str] | None = None,
    matched: object = True,
    ambiguous: object = False,
) -> dict:
    return {
        "timestamp": timestamp,
        "msPlayed": ms,
        "artistName": artist,
        "trackName": track,
        "albumName": album,
        "genres": genres or [],
        "styles": styles or [],
        "matched": matched,
        "ambiguous": ambiguous,
    }


def _data(rows: list[dict]) -> dict:
    return {"records": pd.DataFrame(rows)}


def _reason(payload: dict, key: str) -> dict:
    return next(item for item in payload["reasons"] if item["key"] == key)


def test_reason_keys_are_exclusive_and_sum_to_totals() -> None:
    data = _data(
        [
            _row("2024-01-01T10:00:00Z", MINUTE, track="T1", genres=["Rock"]),
            _row("2024-01-01T11:00:00Z", 2 * MINUTE, track="T2", matched=False),
            _row("2024-01-01T12:00:00Z", 3 * MINUTE, track="T3", matched=None),
            _row("2024-01-01T13:00:00Z", 4 * MINUTE, track="T4", matched=True),
            _row("2024-01-01T14:00:00Z", 5 * MINUTE, artist=None, track="T5"),
        ]
    )
    genres = coverage(data, {})["genres"]

    assert [item["key"] for item in genres["reasons"]] == [
        "tagged",
        "missing-identity",
        "no-match",
        "no-tags",
        "unavailable",
    ]
    assert _reason(genres, "tagged") == {"key": "tagged", "minutes": 1.0, "plays": 1}
    assert _reason(genres, "missing-identity")["minutes"] == pytest.approx(5.0)
    assert _reason(genres, "no-match")["plays"] == 1
    assert _reason(genres, "no-tags")["plays"] == 1
    assert _reason(genres, "unavailable")["plays"] == 1
    assert genres["totals"]["plays"] == sum(item["plays"] for item in genres["reasons"])
    assert genres["totals"]["minutes"] == pytest.approx(
        sum(item["minutes"] for item in genres["reasons"])
    )
    assert genres["totals"]["songs"] == 4
    assert genres["tagged"] == {"minutes": 1.0, "plays": 1, "songs": 1}


def test_ambiguity_is_orthogonal_and_tags_count_once() -> None:
    data = _data(
        [
            _row(
                "2024-01-01T10:00:00Z",
                MINUTE,
                genres=["Rock", "Pop"],
                ambiguous=True,
            ),
        ]
    )
    genres = coverage(data, {})["genres"]

    assert _reason(genres, "tagged")["plays"] == 1
    assert genres["tagged"]["minutes"] == pytest.approx(1.0)
    assert genres["ambiguousMinutes"] == pytest.approx(1.0)
    assert genres["totals"]["plays"] == 1


def test_song_is_tagged_when_any_play_is_tagged() -> None:
    data = _data(
        [
            _row("2024-01-01T10:00:00Z", MINUTE, genres=["Rock"]),
            _row("2024-01-02T10:00:00Z", 2 * MINUTE, genres=[]),
        ]
    )
    genres = coverage(data, {})["genres"]

    assert genres["totals"]["songs"] == 1
    assert genres["tagged"]["songs"] == 1
    assert genres["tagged"]["minutes"] == pytest.approx(1.0)
    assert _reason(genres, "no-tags")["minutes"] == pytest.approx(2.0)


def test_exact_time_uses_utc_year_and_boundaries() -> None:
    data = _data(
        [
            _row("2023-12-31T23:30:00Z", MINUTE, track="late"),
            _row("2024-01-01T00:30:00+01:00", MINUTE, track="offset"),
            _row("2024-01-01T00:30:00Z", MINUTE, track="new"),
        ]
    )

    assert coverage(data, {"year": "2023"})["genres"]["totals"]["plays"] == 2
    assert coverage(data, {"year": "2024"})["genres"]["totals"]["plays"] == 1
    assert coverage(data, {})["genres"]["totals"]["plays"] == 3


def test_usable_rules_and_minimum_play_length() -> None:
    data = _data(
        [
            _row("2024-01-01T10:00:00Z", MIN_PLAY_MS - 1, track="short"),
            _row("2024-01-01T10:00:00Z", MIN_PLAY_MS, track="minimum"),
            _row("2024-01-01T10:00:00Z", MAX_PLAY_MS, track="maximum"),
            _row("2024-01-01T10:00:00Z", MAX_PLAY_MS + 1, track="overlong"),
            _row("2024-01-01T10:00:00Z", -MINUTE, track="negative"),
            _row(None, MINUTE, track="undated"),
        ]
    )
    genres = coverage(data, {})["genres"]

    assert genres["totals"]["plays"] == 2
    assert genres["totals"]["songs"] == 3
    assert genres["totals"]["minutes"] == pytest.approx(
        MAX_PLAY_MS / 60000 + (2 * MIN_PLAY_MS - 1) / 60000
    )


def test_gaps_list_top_five_untagged_exact_albums_only() -> None:
    rows = []
    for index in range(6):
        rows.append(
            _row(
                "2024-01-01T10:00:00Z",
                (index + 1) * MINUTE,
                artist="Art",
                album=f"Album {index}",
                track=f"T{index}",
            )
        )
    rows.append(
        _row("2024-01-01T10:00:00Z", 100 * MINUTE, album="Tagged", genres=["Jazz"])
    )
    rows.append(_row("2024-01-01T10:00:00Z", 50 * MINUTE, album=None, track="x"))
    genres = coverage(_data(rows), {})["genres"]

    assert len(genres["gaps"]) == 5
    assert genres["gaps"][0] == {
        "kind": "album",
        "artist": "Art",
        "album": "Album 5",
        "minutes": pytest.approx(6.0),
        "plays": 1,
    }
    assert all(gap["album"] != "Tagged" for gap in genres["gaps"])


def test_genre_estimate_from_two_unambiguous_albums_with_one_genre() -> None:
    data = _data(
        [
            _row(
                "2024-01-01T10:00:00Z",
                2 * MINUTE,
                artist="Solo",
                album="One",
                track="a",
                genres=["Rock"],
            ),
            _row(
                "2024-01-01T10:00:00Z",
                3 * MINUTE,
                artist="Solo",
                album="Two",
                track="b",
                genres=["Rock"],
            ),
            _row(
                "2024-01-02T10:00:00Z",
                4 * MINUTE,
                artist="Solo",
                album="Three",
                track="c",
                matched=True,
            ),
            _row(
                "2024-01-02T10:00:00Z",
                5 * MINUTE,
                artist="Solo",
                album="Three",
                track="d",
                matched=False,
            ),
        ]
    )
    genres = coverage(data, {"year": "2024"})["genres"]

    assert genres["tagged"]["minutes"] == pytest.approx(5.0)
    assert genres["estimates"] == [
        {"label": "Rock", "minutes": pytest.approx(9.0), "plays": 2}
    ]
    assert genres["estimatedMinutes"] == pytest.approx(9.0)
    assert [(row["track"], row["label"]) for row in genres["estimatedSongs"]] == [
        ("d", "Rock"),
        ("c", "Rock"),
    ]
    assert genres["totals"]["minutes"] == pytest.approx(14.0)


def test_estimate_is_not_added_to_tagged_and_skips_tagged_songs() -> None:
    data = _data(
        [
            _row(
                "2024-01-01T10:00:00Z",
                MINUTE,
                artist="Mix",
                album="A1",
                track="x",
                genres=["Pop"],
            ),
            _row(
                "2024-01-01T10:00:00Z",
                MINUTE,
                artist="Mix",
                album="A2",
                track="y",
                genres=["Pop"],
            ),
            _row(
                "2024-01-02T10:00:00Z",
                MINUTE,
                artist="Mix",
                album="A3",
                track="known",
                genres=["Pop"],
            ),
            _row(
                "2024-01-02T10:00:00Z",
                2 * MINUTE,
                artist="Mix",
                album="A3",
                track="known",
                genres=[],
            ),
            _row(
                "2024-01-03T10:00:00Z",
                4 * MINUTE,
                artist="Mix",
                album="A3",
                track="untagged",
                matched=True,
            ),
        ]
    )
    genres = coverage(data, {"year": "2024"})["genres"]

    assert genres["tagged"]["minutes"] == pytest.approx(3.0)
    assert genres["estimates"] == [
        {"label": "Pop", "minutes": pytest.approx(4.0), "plays": 1}
    ]
    assert genres["estimatedMinutes"] == pytest.approx(4.0)


@pytest.mark.parametrize(
    "rows",
    [
        # Two albums that agree on different genres.
        [
            _row(
                "2024-01-01T10:00:00Z",
                MINUTE,
                artist="Mix",
                album="A1",
                track="x",
                genres=["Rock"],
            ),
            _row(
                "2024-01-01T10:00:00Z",
                MINUTE,
                artist="Mix",
                album="A2",
                track="y",
                genres=["Jazz"],
            ),
            _row("2024-01-01T10:00:00Z", MINUTE, artist="Mix", album="A3", track="z"),
        ],
        # An album carrying two genres makes the artist's evidence ambiguous.
        [
            _row(
                "2024-01-01T10:00:00Z",
                MINUTE,
                artist="Mix",
                album="A1",
                track="x",
                genres=["Rock", "Pop"],
            ),
            _row(
                "2024-01-01T10:00:00Z",
                MINUTE,
                artist="Mix",
                album="A2",
                track="y",
                genres=["Rock"],
            ),
            _row("2024-01-01T10:00:00Z", MINUTE, artist="Mix", album="A3", track="z"),
        ],
        # One unambiguous album is not enough.
        [
            _row(
                "2024-01-01T10:00:00Z",
                MINUTE,
                artist="Mix",
                album="A1",
                track="x",
                genres=["Rock"],
            ),
            _row("2024-01-01T10:00:00Z", MINUTE, artist="Mix", album="A3", track="z"),
        ],
        # An album flagged as ambiguous does not count as evidence.
        [
            _row(
                "2024-01-01T10:00:00Z",
                MINUTE,
                artist="Mix",
                album="A1",
                track="x",
                genres=["Rock"],
            ),
            _row(
                "2024-01-01T10:00:00Z",
                MINUTE,
                artist="Mix",
                album="A2",
                track="y",
                genres=["Rock"],
                ambiguous=True,
            ),
            _row("2024-01-01T10:00:00Z", MINUTE, artist="Mix", album="A3", track="z"),
        ],
    ],
)
def test_no_genre_estimate_without_one_agreed_genre(rows: list[dict]) -> None:
    genres = coverage(_data(rows), {"year": "2024"})["genres"]

    assert genres["estimates"] == []
    assert genres["estimatedMinutes"] == 0.0


def test_namesake_artists_are_not_merged() -> None:
    data = _data(
        [
            _row(
                "2024-01-01T10:00:00Z",
                MINUTE,
                artist="Echo",
                album="A1",
                track="x",
                genres=["Rock"],
            ),
            _row(
                "2024-01-01T10:00:00Z",
                MINUTE,
                artist="Echo",
                album="A2",
                track="y",
                genres=["Rock"],
            ),
            _row(
                "2024-01-01T10:00:00Z",
                2 * MINUTE,
                artist="Echo ",
                album="B1",
                track="z",
            ),
        ]
    )
    genres = coverage(data, {})["genres"]

    assert genres["estimates"] == []


def test_styles_never_receive_estimates() -> None:
    data = _data(
        [
            _row(
                "2024-01-01T10:00:00Z",
                MINUTE,
                artist="Style",
                album="A1",
                track="x",
                genres=["Rock"],
                styles=["Indie"],
            ),
            _row(
                "2024-01-01T10:00:00Z",
                MINUTE,
                artist="Style",
                album="A2",
                track="y",
                genres=["Rock"],
                styles=["Indie"],
            ),
            _row("2024-01-01T10:00:00Z", MINUTE, artist="Style", album="A3", track="z"),
        ]
    )
    styles = coverage(data, {})["styles"]

    assert styles["estimates"] == []
    assert styles["estimatedMinutes"] == 0.0
    assert styles["tagged"]["minutes"] == pytest.approx(2.0)


def test_evidence_uses_full_history_while_totals_use_selected_year() -> None:
    data = _data(
        [
            _row(
                "2023-05-01T10:00:00Z",
                MINUTE,
                artist="Hist",
                album="A1",
                track="x",
                genres=["Folk"],
            ),
            _row(
                "2023-05-02T10:00:00Z",
                MINUTE,
                artist="Hist",
                album="A2",
                track="y",
                genres=["Folk"],
            ),
            _row(
                "2024-05-03T10:00:00Z", 2 * MINUTE, artist="Hist", album="A3", track="z"
            ),
        ]
    )
    genres = coverage(data, {"year": "2024"})["genres"]

    assert genres["totals"]["plays"] == 1
    assert genres["estimates"] == [
        {"label": "Folk", "minutes": pytest.approx(2.0), "plays": 1}
    ]


def test_input_frame_is_not_mutated() -> None:
    data = _data(
        [
            _row(
                "2024-01-01T10:00:00Z",
                MINUTE,
                artist="Solo",
                album="A1",
                track="x",
                genres=["Rock"],
            ),
            _row(
                "2024-01-01T10:00:00Z",
                MINUTE,
                artist="Solo",
                album="A2",
                track="y",
                genres=["Rock"],
            ),
            _row("2024-01-01T10:00:00Z", MINUTE, artist="Solo", album="A3", track="z"),
        ]
    )
    before = copy.deepcopy(data["records"])

    coverage(data, {"year": "2024"})

    pd.testing.assert_frame_equal(data["records"], before)


def test_output_is_json_safe_and_malformed_year_is_rejected() -> None:
    data = _data(
        [
            _row("2024-01-01T10:00:00Z", MINUTE, genres=["Rock"]),
            _row("2024-01-01T10:00:00Z", MINUTE),
        ]
    )
    result = coverage(data, {"year": "2024"})

    json.dumps(result, allow_nan=False)
    assert result["year"] == 2024
    with pytest.raises(ValueError):
        coverage(data, {"year": "24"})


def test_missing_records_give_empty_coverage() -> None:
    result = coverage({}, {})

    assert result["year"] is None
    assert result["genres"]["totals"] == {"minutes": 0.0, "plays": 0, "songs": 0}
    assert result["genres"]["estimates"] == []
