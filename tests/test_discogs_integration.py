"""Synthetic end-to-end checks for local classification at dashboard startup."""

import gzip
import json
import logging
from pathlib import Path

import pandas as pd
import pytest

from scripts.run_dashboard import _load_or_run_pipeline
from src.dashboard.app import DashboardApp
from src.dashboard.tabs.genres import GenresTab
from src.dashboard.tabs.songs import SongsTab
from src.pipeline import discogs_lookup
from src.pipeline.discogs_enrichment import GENRE_SNAPSHOT, DiscogsEnrichment
from src.pipeline.discogs_lookup import read_discogs_lookup


def _dump(xml: str) -> Path:
    """Write a synthetic masters dump in the temporary working directory."""
    path = Path("data/discogs/masters.xml.gz")
    path.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(path, "wt", encoding="utf-8") as stream:
        stream.write(xml)
    return path


def _assert_unmatched(value: object) -> None:
    """Assert a classification is an explicit False, rejecting None.

    :param value: Matched value from a pipeline record
    """
    assert value is not None
    assert bool(value) is False


MASTERS = (
    "<masters>"
    "<master><title>Shared</title><artists><artist><name>Artist A</name>"
    "</artist></artists><genres><genre>Rock</genre></genres></master>"
    "<master><title>Shared</title><artists><artist><name>Artist A</name>"
    "</artist></artists><styles><style>Indie</style></styles></master>"
    "<master><title>Shared</title><artists><artist><name>Artist B</name>"
    "</artist></artists><genres><genre>Electronic</genre></genres></master>"
    "</masters>"
)


def test_opt_in_refresh_builds_and_updates_a_masters_only_lookup(
    history_dir: Path,
) -> None:
    from scripts.refresh_genres import main

    lookup = Path("data/cache/discogs_lookup.json")
    dump = _dump(MASTERS)
    assert not lookup.exists()
    assert main([]) == 0
    records = _load_or_run_pipeline(False, saved_discogs_only=True)[
        "records"
    ].set_index("trackName")
    assert records.loc["Duet (feat. Guest)", "genres"] == ["Rock"]
    assert records.loc["Duet (feat. Guest)", "styles"] == ["Indie"]
    assert not Path("data/discogs/discogs-listening.sqlite").exists()

    original = GENRE_SNAPSHOT.read_bytes()
    _dump(
        MASTERS.replace("<genre>Rock</genre>", "<genre>Pop</genre>").replace(
            "<style>Indie</style>", "<style>Garage Rock</style>"
        )
    )
    assert main([]) == 0
    records = _load_or_run_pipeline(False, saved_discogs_only=True)[
        "records"
    ].set_index("trackName")
    assert records.loc["Duet (feat. Guest)", "genres"] == ["Rock"]
    assert records.loc["Duet (feat. Guest)", "styles"] == ["Indie"]
    assert not lookup.exists()
    snapshot = GENRE_SNAPSHOT.read_bytes()
    assert snapshot != original
    dump.write_bytes(b"broken gzip")
    assert main([]) == 1
    assert not lookup.exists()
    assert GENRE_SNAPSHOT.read_bytes() == snapshot


def test_classification_before_expansion_and_cache_reuse(
    history_dir: Path, caplog: pytest.LogCaptureFixture
) -> None:
    _dump(MASTERS)
    data = _load_or_run_pipeline(False)
    records = data["records"].set_index("trackName")
    duet = records.loc["Duet (feat. Guest)"]
    dance = records.loc["Dance (Mixer Remix)"]
    assert duet["matched"] and duet["ambiguous"]
    assert duet["genres"] == ["Rock"] and duet["styles"] == ["Indie"]
    assert dance["matched"] and dance["styles"] == []
    assert dance["genres"] == ["Electronic"]
    _assert_unmatched(records.loc["Solo", "matched"])
    expanded = data["expanded_records"]
    assert expanded[expanded["artistName"] == "Guest"].iloc[0]["genres"] == ["Rock"]
    assert expanded[expanded["artist_role"] == "remix"].iloc[0]["genres"] == [
        "Electronic"
    ]
    caplog.set_level(logging.INFO, logger="scripts.run_dashboard")
    cached = _load_or_run_pipeline(False)
    assert "Cache is valid" in caplog.text
    _assert_unmatched(cached["records"].set_index("trackName").loc["Solo", "matched"])


def test_changed_history_refreshes_lookup(history_dir: Path) -> None:
    _dump(
        MASTERS.replace(
            "</masters>",
            "<master><title>New</title><artists>"
            "<artist><name>Artist A</name></artist></artists><genres>"
            "<genre>Jazz</genre></genres></master></masters>",
        )
    )
    _load_or_run_pipeline(False)
    history = history_dir / "Streaming_History_Audio_2024.json"
    records = json.loads(history.read_text(encoding="utf-8"))
    records.append(
        {
            **records[0],
            "master_metadata_track_name": "New Track",
            "master_metadata_album_album_name": "New",
        }
    )
    history.write_text(json.dumps(records), encoding="utf-8")
    data = _load_or_run_pipeline(False)
    assert data["records"].set_index("trackName").loc["New Track", "genres"] == ["Jazz"]
    assert data["discogs_warning"] is None


def test_launch_uses_saved_genres_by_original_song_and_album(history_dir: Path) -> None:
    """Publishing a snapshot invalidates the cache and fills only matching gaps."""
    _dump(MASTERS.replace("<genres><genre>Electronic</genre></genres>", ""))
    before = _load_or_run_pipeline(False)["records"].set_index("trackName")
    assert before.loc["Dance (Mixer Remix)", "genres"] == []
    assert before.loc["Duet (feat. Guest)", "genres"] == ["Rock"]

    decisions = [
        ("Artist B", "Dance - Mixer Remix", "Shared", ["Electronic"]),
        ("Artist A", "Duet (feat. Guest)", "Shared", ["Pop"]),
        ("Mixer", "Solo", "Wrong album", ["Jazz"]),
    ]
    GENRE_SNAPSHOT.write_text(
        json.dumps(
            {
                "schema": 1,
                "decisions": [
                    {
                        "artist": artist,
                        "track": track,
                        "album": album,
                        "genres": genres,
                        "source": "related_version_estimate",
                    }
                    for artist, track, album, genres in decisions
                ],
            }
        ),
        encoding="utf-8",
    )
    for _ in range(2):
        data = _load_or_run_pipeline(False)
        records = data["records"].set_index("trackName")
        dance = records.loc["Dance (Mixer Remix)"]
        assert dance["genres"] == ["Electronic"]
        assert dance["genreSource"] == "related_version_estimate"
        assert dance["styles"] == []
        # The saved decision for the exact context (Artist A, Duet, Shared) wins
        # over the album lookup genre, and the lookup style is kept as before.
        duet = records.loc["Duet (feat. Guest)"]
        assert duet["genres"] == ["Pop"]
        assert duet["genreSource"] == "related_version_estimate"
        assert duet["styles"] == ["Indie"]
        assert records.loc["Solo", "genres"] == []
        assert len(records) == len(before)
        assert "Genre estimates account for" in str(GenresTab(data).get_layout())

    GENRE_SNAPSHOT.write_text('{"schema":1,"decisions":[{}]}', encoding="utf-8")
    fallback = _load_or_run_pipeline(False)["records"].set_index("trackName")
    assert fallback.loc["Dance (Mixer Remix)", "genres"] == []
    assert fallback.loc["Duet (feat. Guest)", "genres"] == ["Rock"]


def test_saved_only_launch_does_not_scan_new_masters(history_dir: Path) -> None:
    """The launcher's saved-only mode does not read a replacement masters dump."""
    dump = _dump(MASTERS)
    _load_or_run_pipeline(False)
    dump.write_bytes(b"not a gzip file")

    def reject(*args, **kwargs):
        pytest.fail("Launch must not rebuild Discogs data")

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr("src.pipeline.discogs_enrichment.build_discogs_lookup", reject)
        data = _load_or_run_pipeline(True, saved_discogs_only=True)
    assert data["records"].set_index("trackName").loc[
        "Duet (feat. Guest)", "genres"
    ] == ["Rock"]


def test_failed_refresh_retains_lookup_warns_and_retries(
    history_dir: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    dump = _dump(MASTERS)
    _load_or_run_pipeline(False)
    lookup = Path("data/cache/discogs_lookup.json")
    previous = lookup.read_bytes()
    history = history_dir / "Streaming_History_Audio_2024.json"
    records = json.loads(history.read_text(encoding="utf-8"))
    records.append(
        {
            **records[0],
            "master_metadata_track_name": "New Track",
            "master_metadata_album_album_name": "New",
        }
    )
    history.write_text(json.dumps(records), encoding="utf-8")
    dump.write_bytes(b"not a gzip file")
    from src.pipeline import discogs_enrichment

    original_builder = discogs_enrichment.build_discogs_lookup
    builder_calls: list[tuple] = []

    def spy(*args: object, **kwargs: object) -> None:
        builder_calls.append(args)
        return original_builder(*args, **kwargs)

    monkeypatch.setattr(discogs_enrichment, "build_discogs_lookup", spy)
    for launch in range(1, 3):
        data = _load_or_run_pipeline(False)
        assert len(builder_calls) == launch
        assert lookup.read_bytes() == previous
        rows = data["records"].set_index("trackName")
        assert rows.loc["Duet (feat. Guest)", "genres"] == ["Rock"]
        assert rows.loc["New Track", "matched"] is None
        assert rows.loc["New Track", "styles"] == []
        assert "incomplete" in data["discogs_warning"]
    response = DashboardApp(data).server.test_client().get("/_dash-layout")
    assert b"Discogs classifications may be incomplete" not in response.data
    client = DashboardApp(data).server.test_client()
    dependencies = client.get("/_dash-dependencies").get_json()
    output = next(
        item["output"]
        for item in dependencies
        if "tab-panel-genres.children" in item["output"]
    )
    outputs = [
        {"id": part.rsplit(".", 1)[0], "property": part.rsplit(".", 1)[1]}
        for part in output.strip(".").split("...")
    ]
    response = client.post(
        "/_dash-update-component",
        json={
            "output": output,
            "outputs": outputs,
            "inputs": [{"id": "active-tab", "property": "data", "value": "genres"}],
            "state": [{"id": "rendered-tabs", "property": "data", "value": ["home"]}],
            "changedPropIds": ["active-tab.data"],
        },
    )
    assert response.status_code == 200
    genres = response.get_json()["response"]["tab-panel-genres"]["children"]
    assert "Discogs classifications may be incomplete" in json.dumps(genres)
    assert (
        b"Overview, Artists, Songs, Albums, Library, Genres, Lookup, Sessions, Skips and Platform and shuffle only"
        in client.get("/_dash-layout").data
    )
    period_layout = str(GenresTab(data).get_period_layout().to_plotly_json())
    assert (
        "This period applies to Overview, Artists, Songs, Albums, Library, Genres, Lookup, Sessions, Skips and Platform and shuffle only"
        in period_layout
    )
    assert "Your Music in Full keeps its own year comparison" in period_layout
    assert "genres-period" in period_layout
    _dump("<masters/>")
    recovered = _load_or_run_pipeline(False)
    assert recovered["discogs_warning"] is None
    _assert_unmatched(
        recovered["records"].set_index("trackName").loc["New Track", "matched"]
    )


@pytest.mark.parametrize("unavailable", ["missing", "unreadable"])
def test_unavailable_dump_retains_lookup_and_cache_then_recovers(
    history_dir: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    unavailable: str,
) -> None:
    dump = _dump(MASTERS)
    _load_or_run_pipeline(False)
    lookup = Path("data/cache/discogs_lookup.json")
    previous = read_discogs_lookup(lookup)
    original_open = Path.open
    if unavailable == "missing":
        dump.unlink()
    else:

        def deny_dump(path: Path, *args: object, **kwargs: object):
            if path == dump:
                raise PermissionError("Synthetic unreadable dump")
            return original_open(path, *args, **kwargs)

        monkeypatch.setattr(Path, "open", deny_dump)
    data = _load_or_run_pipeline(False)
    assert "incomplete" in data["discogs_warning"]
    assert data["records"].iloc[0]["genres"] == ["Rock"]
    assert read_discogs_lookup(lookup) == previous
    caplog.set_level(logging.INFO, logger="scripts.run_dashboard")
    caplog.clear()
    _load_or_run_pipeline(False)
    assert "Cache is valid" in caplog.text
    history = history_dir / "Streaming_History_Audio_2024.json"
    records = json.loads(history.read_text(encoding="utf-8"))
    records.append(
        {
            **records[0],
            "master_metadata_track_name": "New Track",
            "master_metadata_album_album_name": "New Album",
        }
    )
    history.write_text(json.dumps(records), encoding="utf-8")
    changed = _load_or_run_pipeline(False)
    assert changed["records"].set_index("trackName").loc["New Track", "matched"] is None
    assert "incomplete" in changed["discogs_warning"]
    assert read_discogs_lookup(lookup) == previous
    if unavailable == "missing":
        _dump(MASTERS)
    else:
        monkeypatch.setattr(Path, "open", original_open)
    recovered = _load_or_run_pipeline(False)
    assert recovered["discogs_warning"] is None
    _assert_unmatched(
        recovered["records"].set_index("trackName").loc["New Track", "matched"]
    )


def test_blank_album_title_has_missing_classification(history_dir: Path) -> None:
    _dump(MASTERS)
    history = history_dir / "Streaming_History_Audio_2024.json"
    records = json.loads(history.read_text(encoding="utf-8"))
    records.append(
        {
            **records[0],
            "master_metadata_track_name": "Untitled Track",
            "master_metadata_album_album_name": "",
        }
    )
    history.write_text(json.dumps(records), encoding="utf-8")
    data = _load_or_run_pipeline(False)
    row = data["records"].set_index("trackName").loc["Untitled Track"]
    # The pipeline does not ask the enricher about blank titles, so the fields
    # are missing (NaN), not None and not empty lists.
    assert pd.isna(row["matched"])
    assert pd.isna(row["ambiguous"])
    assert pd.isna(row["genres"]) and pd.isna(row["styles"])


def test_no_lookup_is_usable_and_cached(
    history_dir: Path, caplog: pytest.LogCaptureFixture
) -> None:
    data = _load_or_run_pipeline(False)
    assert data["records"]["matched"].isna().all()
    assert all(styles == [] for styles in data["records"]["styles"])
    assert "incomplete" in data["discogs_warning"]
    assert (
        DashboardApp(data).server.test_client().get("/_dash-layout").status_code == 200
    )
    caplog.set_level(logging.INFO, logger="scripts.run_dashboard")
    _load_or_run_pipeline(False)
    assert "Cache is valid" in caplog.text


def test_dump_and_lookup_changes_invalidate_cache(history_dir: Path) -> None:
    _dump("<masters/>")
    _assert_unmatched(_load_or_run_pipeline(False)["records"].iloc[0]["matched"])
    _dump(MASTERS)
    assert _load_or_run_pipeline(False)["records"].iloc[0]["genres"] == ["Rock"]
    Path("data/cache/discogs_lookup.json").write_text("[]", encoding="utf-8")
    assert _load_or_run_pipeline(False)["records"].iloc[0]["genres"] == ["Rock"]


def test_builder_type_errors_are_not_hidden(
    history_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from src.pipeline import discogs_enrichment

    _dump(MASTERS)

    def broken(*args: object, **kwargs: object) -> None:
        raise TypeError("programming error")

    monkeypatch.setattr(discogs_enrichment, "build_discogs_lookup", broken)
    with pytest.raises(TypeError, match="programming error"):
        _load_or_run_pipeline(False)


def test_duration_exclusion_and_year_controls_with_enrichment(
    history_dir: Path,
) -> None:
    _dump(MASTERS)
    history = history_dir / "Streaming_History_Audio_2024.json"
    records = json.loads(history.read_text(encoding="utf-8"))
    records.extend(
        [
            {**records[1], "ts": "2023-02-01T12:00:00Z"},
            {
                **records[1],
                "ts": "2022-02-01T12:00:00Z",
                "ms_played": 3600001,
                "master_metadata_track_name": "Excluded",
                "master_metadata_album_album_name": "Excluded Album",
            },
        ]
    )
    history.write_text(json.dumps(records), encoding="utf-8")
    data = _load_or_run_pipeline(False)
    assert data["overlong_records"]["trackName"].tolist() == ["Excluded"]
    assert "Excluded" not in data["records"]["trackName"].tolist()
    assert ("Excluded Album", "Artist A") not in read_discogs_lookup(
        Path("data/cache/discogs_lookup.json")
    )
    assert set(data["plays_per_year"]["year"]) == {2023, 2024}
    layout = SongsTab(data).get_layout().to_plotly_json()
    assert "songs-year-btn" in str(layout)
    assert "2022" not in str(layout)
    assert "2023" in str(layout) and "2024" in str(layout)
    assert (
        DashboardApp(data).server.test_client().get("/_dash-layout").status_code == 200
    )


def test_matching_implementation_change_refreshes_lookup(
    history_dir: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _dump(MASTERS)
    policy = tmp_path / "matching.py"
    policy.write_text("first", encoding="utf-8")
    monkeypatch.setattr(discogs_lookup, "__file__", str(policy))
    _load_or_run_pipeline(False)
    lookup = Path("data/cache/discogs_lookup.json")
    before = lookup.stat().st_ino
    policy.write_text("second", encoding="utf-8")
    _load_or_run_pipeline(False)
    assert lookup.stat().st_ino != before


def test_artist_dump_is_ignored(
    history_dir: Path, caplog: pytest.LogCaptureFixture
) -> None:
    _dump(MASTERS)
    _load_or_run_pipeline(False)
    Path("data/discogs/artists.xml.gz").write_bytes(b"not a gzip file")
    caplog.set_level(logging.INFO, logger="scripts.run_dashboard")
    result = _load_or_run_pipeline(False)
    assert "Cache is valid" in caplog.text
    assert result["discogs_warning"] is None
    assert result["records"].iloc[0]["genres"] == ["Rock"]


def test_lookup_files_contain_only_album_identity_and_classifications(
    history_dir: Path,
) -> None:
    _dump(MASTERS)
    history = history_dir / "Streaming_History_Audio_2024.json"
    records = json.loads(history.read_text(encoding="utf-8"))
    records[0]["ip_addr"] = "203.0.113.7"
    history.write_text(json.dumps(records), encoding="utf-8")
    _load_or_run_pipeline(False)
    lookup = Path("data/cache/discogs_lookup.json")
    assert all(
        set(row)
        == {
            "albumName",
            "artistName",
            "matched",
            "ambiguous",
            "genres",
            "styles",
            "year",
        }
        for row in json.loads(lookup.read_text(encoding="utf-8"))
    )
    assert b"203.0.113.7" not in lookup.read_bytes()
    assert (
        b"203.0.113.7" not in Path("data/cache/discogs_lookup_state.json").read_bytes()
    )


def test_malformed_lookup_with_readable_dump_rebuilds_without_warning(
    history_dir: Path,
) -> None:
    _dump(MASTERS)
    _load_or_run_pipeline(False)
    lookup = Path("data/cache/discogs_lookup.json")
    lookup.write_text("{not valid json", encoding="utf-8")
    data = _load_or_run_pipeline(False)
    assert data["discogs_warning"] is None
    rows = data["records"].set_index("trackName")
    assert rows.loc["Duet (feat. Guest)", "genres"] == ["Rock"]
    assert read_discogs_lookup(lookup)[("Shared", "Artist A")]["genres"] == ["Rock"]


def test_corrupt_lookup_with_unavailable_dump_warns(history_dir: Path) -> None:
    dump = _dump(MASTERS)
    _load_or_run_pipeline(False)
    Path("data/cache/discogs_lookup.json").write_text(
        "{not valid json", encoding="utf-8"
    )
    dump.unlink()
    data = _load_or_run_pipeline(False)
    assert "incomplete" in data["discogs_warning"]
    assert data["records"]["matched"].isna().all()
    response = DashboardApp(data).server.test_client().get("/_dash-layout")
    assert b"Discogs classifications may be incomplete" not in response.data


def test_enrichment_exposes_nullable_master_year(history_dir: Path) -> None:
    _dump(
        "<masters>"
        "<master><title>Dated</title><artists><artist><name>Artist A</name>"
        "</artist></artists><year>1997</year></master>"
        "<master><title>Mixed</title><artists><artist><name>Artist A</name>"
        "</artist></artists><year>1997</year></master>"
        "<master><title>Mixed</title><artists><artist><name>Artist A</name>"
        "</artist></artists><year>1998</year></master>"
        "</masters>"
    )
    albums = pd.DataFrame(
        {
            "albumName": ["Dated", "Mixed", "Missing"],
            "artistName": ["Artist A", "Artist A", "Artist A"],
        }
    )
    frame = DiscogsEnrichment("synthetic-history").enrich(albums)
    assert "year" not in frame.columns
    assert frame["discogsMasterYear"].dtype == "Int64"
    years = dict(zip(frame["albumName"], frame["discogsMasterYear"]))
    assert years["Dated"] == 1997
    assert pd.isna(years["Mixed"])
    assert pd.isna(years["Missing"])
