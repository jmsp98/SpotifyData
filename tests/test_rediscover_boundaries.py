"""Boundary tests for the Rediscover tab using synthetic listening history only.

Each test writes a small synthetic export, runs the real pipeline, and drives
the Dash callbacks through the test client.
"""

import json
from pathlib import Path

import pandas as pd

from src.dashboard.app import DashboardApp
from src.dashboard.tabs.rediscover import _build_song_table, _prepare_records
from src.pipeline.runner import RunPipeline

LIST_OUTPUT = "..rediscover-rules.children...rediscover-song-list.children.."
LIST_OUTPUTS = [
    {"id": "rediscover-rules", "property": "children"},
    {"id": "rediscover-song-list", "property": "children"},
]
DETAIL_OUTPUT = "rediscover-detail.children"
DETAIL_OUTPUTS = {"id": "rediscover-detail", "property": "children"}

REFERENCE_TS = "2024-01-01T12:00:00Z"
URI_A = "spotify:track:0123456789ABCDEFGHIJKL"
URI_B = "spotify:track:ABCDEFGHIJKLMNOPQRSTUV"


def _rec(ts, ms=30000, track="Song", artist="Artist", uri=None) -> dict:
    """Build one raw streaming-history record.

    :param ts: Timestamp string, or None to omit the field
    :param ms: Milliseconds played
    :param track: Track name
    :param artist: Artist name
    :param uri: Optional Spotify track URI
    :return: Raw record dictionary
    """
    record = {
        "ms_played": ms,
        "conn_country": "GB",
        "master_metadata_track_name": track,
        "master_metadata_album_artist_name": artist,
        "master_metadata_album_album_name": "Album",
    }
    if ts is not None:
        record["ts"] = ts
    if uri is not None:
        record["spotify_track_uri"] = uri
    return record


def _many(count: int, ts, **kwargs) -> list[dict]:
    """Repeat one record ``count`` times.

    :param count: Number of copies
    :param ts: Timestamp string
    :param kwargs: Passed to ``_rec``
    :return: List of records
    """
    return [_rec(ts, **kwargs) for _ in range(count)]


def _client(history_dir: Path, records: list[dict]):
    """Write records as the only export, run the pipeline and return a client.

    :param history_dir: Synthetic data directory from the shared fixture
    :param records: Records to write
    :return: Flask test client for the dashboard
    """
    path = history_dir / "Streaming_History_Audio_2024.json"
    path.write_text(json.dumps(records), encoding="utf-8")
    pipeline = RunPipeline(data_dir=history_dir)
    pipeline.run()
    return DashboardApp(pipeline.get_all_data()).server.test_client()


def _post(client, output, outputs, inputs):
    """Post a callback update and return the decoded JSON body.

    :param client: Flask test client
    :param output: Dash output identifier string
    :param outputs: Output descriptors
    :param inputs: Input descriptors
    :return: Parsed response JSON
    """
    response = client.post(
        "/_dash-update-component",
        json={
            "output": output,
            "outputs": outputs,
            "inputs": inputs,
            "state": [],
            "changedPropIds": [f"{inputs[0]['id']}.{inputs[0]['property']}"],
        },
    )
    assert response.status_code == 200
    return response.get_json()["response"]


def _controls(min_plays: int = 25, years: int = 2) -> list[dict]:
    """Control inputs for the list callback.

    :param min_plays: Minimum qualifying plays
    :param years: Years since last heard
    :return: Input descriptors
    """
    return [
        {"id": "rediscover-min-plays", "property": "value", "value": min_plays},
        {"id": "rediscover-years", "property": "value", "value": years},
    ]


def _listing(client, min_plays: int = 25, years: int = 2) -> dict:
    """Render the rules and song list for the given controls.

    :param client: Flask test client
    :param min_plays: Minimum qualifying plays
    :param years: Years since last heard
    :return: Response mapping containing rules and song list
    """
    return _post(
        client,
        LIST_OUTPUT,
        LIST_OUTPUTS,
        _controls(min_plays, years),
    )


def _text(obj) -> str:
    """Serialise a callback payload for substring checks.

    :param obj: Any JSON-compatible payload
    :return: JSON text without ASCII escaping
    """
    return json.dumps(obj, ensure_ascii=False)


def _components(component):
    """Yield every Dash component dictionary in a payload.

    :param component: Nested component payload
    :return: Generator of component dictionaries
    """
    if isinstance(component, dict):
        if "type" in component and "props" in component:
            yield component
        for value in component.values():
            yield from _components(value)
    elif isinstance(component, list):
        for value in component:
            yield from _components(value)


def _position(client, track: str, min_plays: int = 25, years: int = 2) -> int:
    """Find the song-table position of a listed track.

    :param client: Flask test client
    :param track: Track name shown on the button
    :param min_plays: Minimum qualifying plays
    :param years: Years since last heard
    :return: Position used by the detail callback
    """
    listing = _listing(client, min_plays, years)
    for component in _components(listing["rediscover-song-list"]["children"]):
        identifier = component["props"].get("id")
        if isinstance(identifier, dict) and track in _text(component):
            return identifier["index"]
    raise AssertionError(f"{track!r} not listed")


def _detail(client, track: str, min_plays: int = 25, years: int = 2) -> str:
    """Render the detail panel for a listed track.

    :param client: Flask test client
    :param track: Track name shown on the button
    :param min_plays: Minimum qualifying plays
    :param years: Years since last heard
    :return: Serialised detail payload
    """
    position = _position(client, track, min_plays, years)
    result = _post(
        client,
        DETAIL_OUTPUT,
        DETAIL_OUTPUTS,
        [
            {"id": "rediscover-selected", "property": "data", "value": position},
            *_controls(min_plays, years),
        ],
    )
    return _text(result)


def _listed(client, track: str, min_plays: int = 25, years: int = 2) -> bool:
    """Whether a track appears in the song list.

    :param client: Flask test client
    :param track: Track name
    :param min_plays: Minimum qualifying plays
    :param years: Years since last heard
    :return: True when the track is listed
    """
    return track in _text(_listing(client, min_plays, years)["rediscover-song-list"])


def _reference_record() -> dict:
    """A recent, qualifying record that fixes the reference at REFERENCE_TS.

    :return: Raw record for a track that never qualifies for the list
    """
    return _rec(REFERENCE_TS, track="Anchor", artist="Anchor artist")


def test_exact_threshold_includes_and_one_less_excludes(history_dir: Path) -> None:
    """Exactly 25 qualifying plays at 30000ms qualifies; 24 plus a 29999ms does not."""
    records = [_reference_record()]
    records += _many(25, "2020-01-01T12:00:00Z", track="Exactly Thirty")
    records += _many(24, "2020-01-01T12:00:00Z", track="Just Under")
    records += [_rec("2020-01-01T12:00:00Z", ms=29999, track="Just Under")]
    client = _client(history_dir, records)

    assert _listed(client, "Exactly Thirty")
    assert not _listed(client, "Just Under")
    assert "Total qualifying plays: 25" in _detail(client, "Exactly Thirty")


def test_invalid_and_empty_identities_are_not_coerced_into_songs() -> None:
    records = pd.DataFrame(
        [
            {
                "artistName": artist,
                "trackName": track,
                "timestamp": REFERENCE_TS,
                "msPlayed": 30000,
            }
            for artist, track in [
                ("Artist", "Song"),
                (" Artist ", "Song"),
                ("Artist", " Song "),
                (" ", "Song"),
                ("Artist", "\t"),
                (None, "Song"),
                ("Artist", None),
                (123, "Song"),
                ("Artist", 42),
            ]
        ]
    )
    songs, yearly = _build_song_table(_prepare_records(records))
    assert set(zip(songs["artist"], songs["track"])) == {
        ("Artist", "Song"),
        (" Artist ", "Song"),
        ("Artist", " Song "),
    }
    assert songs["plays"].tolist() == [1, 1, 1]
    assert yearly.to_dict() == {
        ("Artist", "Song", 2024): 1,
        (" Artist ", "Song", 2024): 1,
        ("Artist", " Song ", 2024): 1,
    }
    empty, empty_yearly = _build_song_table(_prepare_records(records.iloc[3:]))
    assert empty.empty and empty_yearly.empty


def test_calendar_cutoff_is_inclusive_and_one_second_later_is_excluded(
    history_dir: Path,
) -> None:
    """Last heard exactly at the cutoff is included; one second after is excluded."""
    records = [_reference_record()]
    records += _many(24, "2020-06-01T12:00:00Z", track="On Cutoff")
    records += [_rec("2022-01-01T12:00:00Z", track="On Cutoff")]
    records += _many(24, "2020-06-01T12:00:00Z", track="One Second Late")
    records += [_rec("2022-01-01T12:00:01Z", track="One Second Late")]
    client = _client(history_dir, records)

    rules = _text(_listing(client)["rediscover-rules"])
    assert "01 January 2022 at 12:00 UTC" in rules

    assert _listed(client, "On Cutoff")
    assert not _listed(client, "One Second Late")


def test_cutoff_uses_calendar_years_across_leap_day(history_dir: Path) -> None:
    """One calendar year before 29 February 2024 is 28 February 2023, not 365 days."""
    records = [_rec("2024-02-29T12:00:00Z", track="Anchor", artist="Anchor artist")]
    records += _many(24, "2020-06-01T12:00:00Z", track="Leap Edge")
    records += [_rec("2023-02-28T12:00:00Z", track="Leap Edge")]
    records += _many(24, "2020-06-01T12:00:00Z", track="Leap Late")
    records += [_rec("2023-02-28T12:00:01Z", track="Leap Late")]
    client = _client(history_dir, records)

    rules = _text(_listing(client, years=1)["rediscover-rules"])
    assert "28 February 2023 at 12:00 UTC" in rules
    assert _listed(client, "Leap Edge", years=1)
    assert not _listed(client, "Leap Late", years=1)


def test_short_recent_record_moves_last_heard_but_not_play_count(
    history_dir: Path,
) -> None:
    """A 29999ms record at the reference keeps the song off the list but is not a play."""
    records = [_reference_record()]
    records += _many(25, "2020-01-01T12:00:00Z", track="Short Recent")
    records += [_rec(REFERENCE_TS, ms=29999, track="Short Recent")]
    records += _many(25, "2020-01-01T12:00:00Z", track="Old Only")
    records += [_rec("2020-01-02T12:00:00Z", ms=29999, track="Old Only")]
    client = _client(history_dir, records)

    assert not _listed(client, "Short Recent")
    assert _listed(client, "Old Only")
    detail = _detail(client, "Old Only")
    assert "Total qualifying plays: 25" in detail
    assert "Last observed: 02 January 2020 at 12:00 UTC" in detail


def test_missing_timestamp_is_ignored(history_dir: Path) -> None:
    """Undated records neither count as plays nor move the reference date."""
    records = [_reference_record()]
    records += _many(25, "2020-01-01T12:00:00Z", track="Dated Only")
    records += _many(30, None, track="Undated Only")
    records += [_rec(None, track="Dated Only")]
    records += [_rec("", track="Dated Only")]
    client = _client(history_dir, records)

    rules = _text(_listing(client)["rediscover-rules"])
    assert "01 January 2024 at 12:00 UTC" in rules
    assert not _listed(client, "Undated Only")
    assert _listed(client, "Dated Only")
    assert "Total qualifying plays: 25" in _detail(client, "Dated Only")


def test_no_dated_records_shows_no_reference(history_dir: Path) -> None:
    """With no timestamps at all the tab reports no reference and lists nothing."""
    client = _client(history_dir, _many(30, None, track="Undated"))

    listing = _listing(client)
    assert "no reference date is set" in _text(listing["rediscover-rules"])
    assert "No songs to show." in _text(listing["rediscover-song-list"])


def test_reference_is_last_dated_record_not_today(history_dir: Path) -> None:
    """Cutoff is derived from the export's latest record, so a 2023 play is stale."""
    records = [_reference_record()]
    records += _many(25, "2023-06-01T12:00:00Z", track="Recent Enough")
    client = _client(history_dir, records)

    rules = _text(_listing(client, years=1)["rediscover-rules"])
    assert "01 January 2024 at 12:00 UTC" in rules
    assert "This is not today's date" in rules
    assert "01 January 2023 at 12:00 UTC" in rules
    assert not _listed(client, "Recent Enough", years=1)


def test_ties_sorted_by_last_heard_then_stable_order(history_dir: Path) -> None:
    """Equal plays order by earlier last heard; more plays always come first."""
    records = [_reference_record()]
    records += _many(25, "2020-01-01T12:00:00Z", track="Tie B", artist="Same")
    records += _many(25, "2020-01-01T12:00:00Z", track="Tie A", artist="Same")
    records += _many(26, "2021-01-01T12:00:00Z", track="More Plays", artist="Same")
    records += _many(25, "2019-01-01T12:00:00Z", track="Earlier", artist="Same")
    client = _client(history_dir, records)

    listed = _text(_listing(client)["rediscover-song-list"])
    more, earlier, tie_a, tie_b = (
        listed.index(name) for name in ("More Plays", "Earlier", "Tie A", "Tie B")
    )
    assert more < earlier < tie_a < tie_b


def test_tied_peak_year_uses_earliest_year_regardless_of_record_order(
    history_dir: Path,
) -> None:
    older = _many(13, "2019-01-01T12:00:00Z", track="Tied Peak")
    newer = _many(13, "2020-01-01T12:00:00Z", track="Tied Peak")

    for records in (older + newer, newer + older):
        client = _client(history_dir, [_reference_record(), *records])
        detail = _detail(client, "Tied Peak")
        assert "Total qualifying plays: 26" in detail
        assert "Peak year: 2019 (13 plays)" in detail


def test_sparse_history_with_single_record(history_dir: Path) -> None:
    """A single dated record anchors the reference and cannot be stale itself."""
    client = _client(history_dir, [_rec(REFERENCE_TS, track="Only")])

    assert not _listed(client, "Only", min_plays=1, years=1)
    assert "No songs meet both rules" in _text(_listing(client, 1, 1))

    client = _client(
        history_dir, [_rec(REFERENCE_TS, track="Only"), _rec("2020-01-01T12:00:00Z")]
    )
    assert _listed(client, "Song", min_plays=1, years=2)


def test_absent_spotify_uri_shows_no_link(history_dir: Path) -> None:
    """A song whose records carry no URI shows the unavailable note, not a link."""
    records = [_reference_record()]
    records += _many(25, "2020-01-01T12:00:00Z", track="No Link")
    client = _client(history_dir, records)

    detail = _detail(client, "No Link")
    assert "Spotify link unavailable" in detail
    assert "open.spotify.com" not in detail


def test_one_uri_among_absent_records_is_linked(history_dir: Path) -> None:
    """Records without a URI are ignored when exactly one valid URI exists."""
    records = [_reference_record()]
    records += _many(24, "2020-01-01T12:00:00Z", track="Partial Link")
    records += [_rec("2020-01-01T12:00:00Z", track="Partial Link", uri=URI_A)]
    client = _client(history_dir, records)

    detail = _detail(client, "Partial Link")
    assert f"https://open.spotify.com/track/{URI_A.split(':')[-1]}" in detail


def test_conflicting_uris_show_no_link(history_dir: Path) -> None:
    """Two distinct valid URIs for one song mean no link is shown."""
    records = [_reference_record()]
    records += _many(24, "2020-01-01T12:00:00Z", track="Conflict", uri=URI_A)
    records += [_rec("2020-01-01T12:00:00Z", track="Conflict", uri=URI_B)]
    client = _client(history_dir, records)

    detail = _detail(client, "Conflict")
    assert "Spotify link unavailable" in detail
    assert "open.spotify.com" not in detail


def test_malformed_uris_do_not_produce_links(history_dir: Path) -> None:
    malformed = [
        "javascript:alert(1)",
        "spotify:album:0123456789ABCDEFGHIJKL",
        "spotify:track:0123456789ABCDEFGHIJK",
        "spotify:track:0123456789ABCDEFGHIJK!",
        f"{URI_A}?redirect=https://example.com",
        f"https://open.spotify.com/track/{URI_A.split(':')[-1]}",
    ]
    records = [_reference_record()]
    for index, uri in enumerate(malformed):
        records += _many(25, "2020-01-01T12:00:00Z", track=f"Invalid {index}", uri=uri)
    records += _many(24, "2020-01-01T12:00:00Z", track="Mixed", uri=malformed[0])
    records += [_rec("2020-01-01T12:00:00Z", track="Mixed", uri=URI_A)]
    client = _client(history_dir, records)

    for index in range(len(malformed)):
        detail = _detail(client, f"Invalid {index}")
        assert "Spotify link unavailable" in detail
        assert not any(
            "href" in component["props"]
            for component in _components(json.loads(detail))
        )

    detail = _detail(client, "Mixed")
    links = [
        component["props"]
        for component in _components(json.loads(detail))
        if "href" in component["props"]
    ]
    assert len(links) == 1
    assert links[0]["href"] == f"https://open.spotify.com/track/{URI_A.split(':')[-1]}"
    assert links[0]["rel"] == "noopener noreferrer"
