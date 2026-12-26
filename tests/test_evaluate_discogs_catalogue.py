"""End-to-end checks for the Discogs catalogue tagging evaluation.

Every input is synthetic and written under pytest's temporary directory. Names
are fictional and the real listening export is never read.
"""

import gzip
import hashlib
import json
import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Any

import pytest

from scripts.evaluate_discogs_catalogue import evaluate, main
from src.pipeline.discogs_catalogue import load_catalogue

_ARTIST = 10
_OTHER = 20


def _release(
    release_id: int,
    artist_id: int,
    artist: str,
    title: str,
    genres: list[str],
    tracks: list[tuple[str, str | None]],
    *,
    compilation: bool = False,
) -> str:
    """Render one synthetic release. Each track is (title, featured artist or None).

    :param release_id: Discogs release id.
    :param artist_id: Release-level artist id.
    :param artist: Release-level artist name.
    :param title: Release title.
    :param genres: Broad genres for the release.
    :param tracks: Track titles with an optional featured guest by name.
    :param compilation: Whether the format is described as a compilation.
    :return: XML for one release element.
    """
    description = "Compilation" if compilation else "Album"
    genre_xml = "".join(f"<genre>{genre}</genre>" for genre in genres)
    track_xml = []
    for position, (track_title, guest) in enumerate(tracks, 1):
        extra = ""
        if guest is not None:
            extra = (
                "<extraartists><artist><id>30</id>"
                f"<name>{guest}</name><role>Featuring</role></artist></extraartists>"
            )
        track_xml.append(
            f"<track><position>{position}</position><title>{track_title}</title>"
            f"<duration>3:00</duration>{extra}</track>"
        )
    return (
        f'<release id="{release_id}" status="Accepted">'
        f"<artists><artist><id>{artist_id}</id><name>{artist}</name></artist></artists>"
        f"<title>{title}</title>"
        '<labels><label name="Label" catno="L-1"/></labels>'
        '<formats><format name="CD" qty="1">'
        f"<descriptions><description>{description}</description></descriptions>"
        "</format></formats>"
        f"<genres>{genre_xml}</genres>"
        "<country>UK</country><released>2001-01-01</released>"
        "<master_id>0</master_id>"
        f"<tracklist>{''.join(track_xml)}</tracklist>"
        "</release>"
    )


def _releases_dump() -> str:
    """Build the synthetic releases dump covering each evidence rule.

    :return: XML text for the releases dump.
    """
    releases = [
        _release(
            1,
            _ARTIST,
            "Solo",
            "Album A",
            ["Electronic"],
            [("Song X", None), ("Song X (Remix)", None)],
        ),
        _release(
            2,
            _ARTIST,
            "Solo",
            "Hits Collection",
            ["Pop"],
            [("Song X", None)],
            compilation=True,
        ),
        _release(
            3, _ARTIST, "Solo", "Other Album", ["Rock", "Pop"], [("Song Y", None)]
        ),
        _release(4, _ARTIST, "Solo", "Live", ["Rock"], [("Song Y", None)]),
        _release(5, _ARTIST, "Solo", "Jazz Album", ["Jazz"], [("Song Z", None)]),
        _release(6, _ARTIST, "Solo", "Folk Thing", ["Folk"], [("Song Z", None)]),
        _release(7, _ARTIST, "Solo", "Plain Record", [], [("Song W", None)]),
        _release(
            8, _OTHER, "Other Person", "Guest Album", ["Hip Hop"], [("Song F", "Solo")]
        ),
        _release(
            9,
            _ARTIST,
            "Solo",
            "Various Hits",
            ["Pop"],
            [("Song C", None)],
            compilation=True,
        ),
        _release(
            10, _ARTIST, "Solo", "Solo Record", ["Electronic"], [("Song C", None)]
        ),
    ]
    return (
        '<?xml version="1.0" encoding="UTF-8"?><releases>'
        + "".join(releases)
        + "</releases>"
    )


def _play(
    artist: str | None,
    track: str | None,
    album: str | None,
    ms: Any,
) -> dict[str, Any]:
    """Build one raw history record in the export's field names.

    :param artist: Album artist name.
    :param track: Track name.
    :param album: Album name.
    :param ms: Milliseconds played, as exported.
    :return: A raw record.
    """
    return {
        "ts": "2023-06-01T10:00:00Z",
        "ms_played": ms,
        "master_metadata_track_name": track,
        "master_metadata_album_artist_name": artist,
        "master_metadata_album_album_name": album,
    }


MINUTE = 60_000


def _history_records() -> list[dict[str, Any]]:
    """Synthetic plays covering tagging outcomes and invalid rows.

    :return: Raw records in export order.
    """
    return [
        _play("Solo", "Song X", "Album A", 3 * MINUTE),
        _play("Solo", "Song X", "Album A", 3 * MINUTE),
        _play("Solo", "Song Y", "Other Album", 2 * MINUTE),
        _play("Solo", "Song Z", "Album Z", MINUTE),
        _play("Solo", "Song W", "Album W", MINUTE),
        _play("Solo", "Song F", "Guest Album", MINUTE),
        _play("Solo", "Song X (Instrumental)", "Album A", MINUTE),
        _play("Solo", "Song L", "Album L", MINUTE),
        _play("Solo", "Song C", "Unrelated Album", MINUTE),
        # Invalid or non-music rows: must be excluded from every count.
        _play("Solo", "Song X", "Album A", 0),
        _play("Solo", "Song X", "Album A", -5),
        _play("Solo", "Song X", "Album A", True),
        _play("Solo", "Song X", "Album A", "abc"),
        _play("Solo", "Song X", "Album A", 4_000_000),
        _play("Solo", "Song X", "Album A", None),
        _play(None, None, None, MINUTE),
    ]


# Expected totals for the default fixtures, derived by hand from the rules.
EXPECTED: dict[str, Any] = {
    "history": {
        "eligible_events": 9,
        "eligible_minutes": 14.0,
        "distinct_songs": 8,
        "distinct_albums": 7,
    },
    "lookup": {"provided": True, "records": 1},
    "catalogue": {
        "songs_with_candidates": 6,
        "songs_tagged": 3,
        "songs_conflicting": 1,
        "songs_ambiguous_identity": 0,
        "songs_no_genre_evidence": 1,
        "songs_no_primary_evidence": 1,
        "songs_no_candidate": 2,
        "songs_resolved_by_album_match": 2,
    },
    "untagged": {
        "before": {
            "untagged_events": 8,
            "untagged_minutes": 13.0,
            "untagged_albums": 6,
        },
        "after": {
            "untagged_events": 4,
            "untagged_minutes": 4.0,
            "untagged_albums": 3,
        },
    },
    "genre_coverage": {
        "songs_before": 1,
        "songs_after": 4,
        "minutes_before": 1.0,
        "minutes_after": 10.0,
    },
    "baseline": {
        "songs": 8,
        "events": 9,
        "minutes": 14.0,
        "genres": {
            "Ambient": {"songs": 1, "minutes": 1.0},
            "Electronic": {"songs": 2, "minutes": 7.0},
            "Pop": {"songs": 1, "minutes": 2.0},
            "Rock": {"songs": 1, "minutes": 2.0},
        },
    },
}


@pytest.fixture
def workspace(tmp_path: Path) -> dict[str, Path]:
    """Create synthetic history, catalogue and legacy lookup inputs.

    :param tmp_path: Pytest temporary directory.
    :return: Paths for the history folder, catalogue, lookup and dump.
    """
    history = tmp_path / "history"
    history.mkdir()
    (history / "Streaming_History_Audio_2023.json").write_text(
        json.dumps(_history_records()), encoding="utf-8"
    )

    dump = tmp_path / "releases.xml.gz"
    with gzip.open(dump, "wt", encoding="utf-8") as stream:
        stream.write(_releases_dump())
    catalogue = tmp_path / "discogs.sqlite"
    with sqlite3.connect(catalogue) as db:
        load_catalogue(db, {"releases": dump}, check_space=lambda: None)

    lookup = tmp_path / "lookup.json"
    # Legacy lookup: no year field at all.
    lookup.write_text(
        json.dumps(
            [
                {
                    "albumName": "Album L",
                    "artistName": "Solo",
                    "matched": True,
                    "ambiguous": False,
                    "genres": ["Ambient"],
                    "styles": [],
                }
            ]
        ),
        encoding="utf-8",
    )
    return {"history": history, "catalogue": catalogue, "lookup": lookup, "dump": dump}


def _run(
    capsys: pytest.CaptureFixture[str], args: list[str]
) -> tuple[int, dict[str, Any] | None]:
    """Run the CLI and parse its JSON output when it succeeds.

    :param capsys: Pytest capture fixture.
    :param args: Command-line arguments.
    :return: Exit status and parsed summary, or None on failure.
    """
    status = main(args)
    out = capsys.readouterr().out
    return status, (json.loads(out) if status == 0 else None)


def _args(paths: dict[str, Path], *, lookup: bool = True) -> list[str]:
    """Build the CLI argument list for the synthetic inputs.

    :param paths: Fixture paths.
    :param lookup: Whether to pass the legacy lookup.
    :return: Arguments for ``main``.
    """
    args = [
        "--history",
        str(paths["history"]),
        "--catalogue",
        str(paths["catalogue"]),
    ]
    if lookup:
        args += ["--lookup", str(paths["lookup"])]
    return args


def _snapshot(root: Path) -> dict[str, str]:
    """Hash every file under a directory so mutations can be detected.

    :param root: Directory to snapshot.
    :return: Relative path to SHA-256 digest.
    """
    return {
        str(path.relative_to(root)): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(root.rglob("*"))
        if path.is_file()
    }


def test_end_to_end_counts_are_aggregate_and_exact(
    workspace: dict[str, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    """Counts match the hand-derived totals for each evidence rule."""
    status, summary = _run(capsys, _args(workspace))

    assert status == 0
    assert summary == EXPECTED


def test_progress_preserves_json_output(
    workspace: dict[str, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    """Progress reports aggregate counts separately from the JSON report."""
    assert main([*_args(workspace), "--progress"]) == 0
    output = capsys.readouterr()
    assert json.loads(output.out) == EXPECTED
    total = EXPECTED["history"]["distinct_songs"]
    assert f"Checked {total}/{total} pairs (100.0%," in output.err


def test_fresh_song_family_pass_adds_only_empty_contexts(
    workspace: dict[str, Path], capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """The fresh run can add sibling-version evidence without using saved decisions."""
    baseline = tmp_path / "baseline.json"
    assert (
        main([*_args(workspace), "--improved", "--decisions-out", str(baseline)]) == 0
    )
    capsys.readouterr()
    status, summary = _run(
        capsys,
        [*_args(workspace), "--song-families", "--compare-decisions", str(baseline)],
    )
    assert status == 0
    assert summary is not None
    assert summary["comparison"] == {
        "lost_contexts": 0,
        "changed_genre_contexts": 0,
        "changed_source_only_contexts": 0,
        "added_contexts": 1,
    }
    assert summary["refinement"]["added_contexts_by_source"] == {
        "related_version_estimate": 1
    }


def test_output_contains_no_names_years_or_identifiers(
    workspace: dict[str, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    """The printed report carries counts and genre totals, never names or years."""
    main(_args(workspace))
    out = capsys.readouterr().out

    for private in ("Solo", "Song", "Album", "year", "release"):
        assert private not in out


def test_without_lookup_every_play_is_untagged_before(
    workspace: dict[str, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    """With no lookup the before stage counts every valid play as untagged."""
    status, summary = _run(capsys, _args(workspace, lookup=False))

    assert status == 0
    assert summary["lookup"] == {"provided": False, "records": 0}
    assert summary["untagged"]["before"] == {
        "untagged_events": 9,
        "untagged_minutes": 14.0,
        "untagged_albums": 7,
    }
    assert summary["untagged"]["after"] == {
        "untagged_events": 5,
        "untagged_minutes": 5.0,
        "untagged_albums": 4,
    }


def test_inputs_are_not_mutated(
    workspace: dict[str, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    """Running the evaluation leaves every input byte-identical and adds no files."""
    root = workspace["history"].parent
    before = _snapshot(root)

    assert main(_args(workspace)) == 0
    capsys.readouterr()

    assert _snapshot(root) == before


@pytest.mark.parametrize(
    "key",
    ["catalogue", "history"],
)
def test_missing_required_inputs_exit_two(
    workspace: dict[str, Path],
    capsys: pytest.CaptureFixture[str],
    key: str,
    tmp_path: Path,
) -> None:
    """A missing catalogue or history folder fails without a traceback."""
    paths = dict(workspace)
    paths[key] = tmp_path / "missing"

    assert main(_args(paths)) == 2
    assert capsys.readouterr().out == ""


def test_missing_lookup_exits_two(
    workspace: dict[str, Path], capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """A lookup path that does not exist fails before any evaluation."""
    paths = dict(workspace)
    paths["lookup"] = tmp_path / "absent.json"

    assert main(_args(paths)) == 2
    assert capsys.readouterr().out == ""


@pytest.mark.parametrize(
    "content",
    [
        "{not json",
        json.dumps({"albumName": "A"}),
        json.dumps(["not an object"]),
        json.dumps([{"albumName": 1, "artistName": "B", "genres": []}]),
        json.dumps([{"albumName": "A", "artistName": "B", "genres": "Rock"}]),
    ],
)
def test_invalid_lookup_exits_two(
    workspace: dict[str, Path],
    capsys: pytest.CaptureFixture[str],
    content: str,
) -> None:
    """Malformed lookup JSON or records are rejected without output."""
    workspace["lookup"].write_text(content, encoding="utf-8")

    assert main(_args(workspace)) == 2
    assert capsys.readouterr().out == ""


def test_corrupt_catalogue_exits_two(
    workspace: dict[str, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    """A file that is not an SQLite database is reported as a failure."""
    workspace["catalogue"].write_bytes(b"not a database at all" * 100)

    assert main(_args(workspace)) == 2
    assert capsys.readouterr().out == ""


def test_empty_history_folder_exits_two(
    workspace: dict[str, Path], capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """A history folder with no export files is a clear failure."""
    empty = tmp_path / "empty"
    empty.mkdir()
    paths = dict(workspace)
    paths["history"] = empty

    assert main(_args(paths)) == 2
    assert capsys.readouterr().out == ""


def _build_catalogue(
    path: Path,
    releases: list[str],
    *,
    seed_table: bool = False,
    seeds: list[tuple[str, int]] | None = None,
    aliases: list[tuple[int, int]] | None = None,
) -> Path:
    """Build a synthetic catalogue, optionally adding seed and alias tables.

    :param path: SQLite file to create.
    :param releases: Release XML fragments from ``_release``.
    :param seed_table: Whether to create ``catalogue_artist_seeds``.
    :param seeds: Name and artist ID rows for the seed table.
    :param aliases: Artist and alias ID pairs for ``artist_aliases``.
    :return: The catalogue path.
    """
    dump = path.with_suffix(".xml.gz")
    with gzip.open(dump, "wt", encoding="utf-8") as stream:
        stream.write(
            '<?xml version="1.0" encoding="UTF-8"?><releases>'
            + "".join(releases)
            + "</releases>"
        )
    with closing(sqlite3.connect(path)) as db:
        load_catalogue(db, {"releases": dump}, check_space=lambda: None)
        if seed_table:
            db.execute(
                "CREATE TABLE catalogue_artist_seeds"
                "(name TEXT PRIMARY KEY, artist_id INTEGER NOT NULL)"
            )
            db.executemany(
                "INSERT INTO catalogue_artist_seeds VALUES (?, ?)", seeds or []
            )
        for artist_id, alias_id in aliases or []:
            db.execute(
                "INSERT INTO artist_aliases(artist_id, alias_id, name) "
                "VALUES (?, ?, ?)",
                (artist_id, alias_id, "alias"),
            )
        db.commit()
    return path


def _evaluate_synthetic(
    tmp_path: Path,
    releases: list[str],
    plays: list[dict[str, Any]],
    *,
    improved: bool = False,
    **catalogue_options: Any,
) -> dict[str, Any]:
    """Evaluate one synthetic history against one synthetic catalogue.

    :param tmp_path: Directory that receives the inputs. Must be unique per call.
    :param releases: Release XML fragments.
    :param plays: Raw history records.
    :param improved: Enable revised matching and artist estimates.
    :param catalogue_options: Passed through to ``_build_catalogue``.
    :return: The evaluation summary.
    """
    history = tmp_path / "history"
    history.mkdir(parents=True)
    (history / "Streaming_History_Audio_2023.json").write_text(
        json.dumps(plays), encoding="utf-8"
    )
    catalogue = _build_catalogue(
        tmp_path / "discogs.sqlite", releases, **catalogue_options
    )
    return evaluate(history, catalogue, improved=improved)


def test_improved_report_separates_artist_estimates(tmp_path: Path) -> None:
    """An artist estimate adds coverage without becoming track evidence."""
    releases = [
        _release(1, 40, "Solo", "First", ["Rock"], [("Known", None)]),
        _release(2, 40, "Solo", "Second", ["Rock"], [("Other", None)]),
    ]
    summary = _evaluate_synthetic(
        tmp_path,
        releases,
        [
            _play("Solo", "Known", "First", MINUTE),
            _play("Solo", "Missing", "Third", 2 * MINUTE),
        ],
        improved=True,
        seed_table=True,
        seeds=[("Solo", 40)],
    )

    assert summary["genre_coverage"]["songs_after"] == 1
    assert summary["artist_estimates"] == {
        "additional_songs": 1,
        "additional_minutes": 2.0,
        "combined_songs": 2,
        "combined_minutes": 3.0,
        "remaining_songs": 0,
    }


def test_seed_id_resolves_name_and_expands_aliases_both_ways(tmp_path: Path) -> None:
    """A seeded name reaches an alias credit only through the alias links.

    The alias row runs from the release artist to the seed, so the expansion
    must follow it in reverse. Without the seed table the name search misses.
    """
    releases = [
        _release(1, 12, "Alias Name", "Q Record", ["Folk"], [("Song Q", None)]),
    ]
    plays = [_play("Solo", "Song Q", "Album Q", MINUTE)]

    seeded = _evaluate_synthetic(
        tmp_path / "seeded",
        releases,
        plays,
        seed_table=True,
        seeds=[("Solo", 10)],
        aliases=[(12, 10)],
    )
    unseeded = _evaluate_synthetic(tmp_path / "unseeded", releases, plays)

    assert seeded["catalogue"]["songs_tagged"] == 1
    assert seeded["baseline"]["genres"] == {"Folk": {"songs": 1, "minutes": 1.0}}
    assert unseeded["catalogue"]["songs_no_candidate"] == 1
    assert unseeded["catalogue"]["songs_tagged"] == 0


def test_name_missing_from_seed_table_uses_name_search(tmp_path: Path) -> None:
    """A table that does not list the name falls back to searching by name."""
    releases = [
        _release(1, _ARTIST, "Solo", "Solo Record", ["Electronic"], [("Song Q", None)])
    ]
    plays = [_play("Solo", "Song Q", "Album Q", MINUTE)]

    summary = _evaluate_synthetic(
        tmp_path, releases, plays, seed_table=True, seeds=[("Someone Else", 99)]
    )

    assert summary["catalogue"]["songs_tagged"] == 1
    assert summary["baseline"]["genres"] == {"Electronic": {"songs": 1, "minutes": 1.0}}


def test_ambiguous_name_search_gets_no_credit_without_album_identity(
    tmp_path: Path,
) -> None:
    """Two same-named artists with no unique album support receive no genre.

    The album-backed track still resolves to its single identity and is tagged.
    """
    releases = [
        _release(1, 40, "Twin", "Single T", ["Rock"], [("Song T", None)]),
        _release(2, 41, "Twin", "Single T2", ["Jazz"], [("Song T", None)]),
        _release(3, 40, "Twin", "Album U", ["Rock"], [("Song U", None)]),
        _release(4, 41, "Twin", "Other Album", ["Jazz"], [("Song U", None)]),
    ]
    plays = [
        _play("Twin", "Song T", "Album Nope", MINUTE),
        _play("Twin", "Song U", "Album U", 2 * MINUTE),
    ]

    summary = _evaluate_synthetic(tmp_path, releases, plays)

    assert summary["catalogue"]["songs_ambiguous_identity"] == 1
    assert summary["catalogue"]["songs_conflicting"] == 0
    assert summary["catalogue"]["songs_tagged"] == 1
    assert summary["catalogue"]["songs_resolved_by_album_match"] == 1
    assert summary["baseline"]["genres"] == {"Rock": {"songs": 1, "minutes": 2.0}}
    assert summary["untagged"]["after"] == {
        "untagged_events": 1,
        "untagged_minutes": 1.0,
        "untagged_albums": 1,
    }


def test_each_listening_album_uses_its_own_top_tier(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A track played under two albums is judged per album, not by their union.

    Each album matches a different release, so each row takes its own genre.
    The union approach would see two album matches and report a conflict. The
    search runs once for the pair, shared by both albums.
    """
    import scripts.evaluate_discogs_catalogue as module

    calls: list[tuple[str, str]] = []
    original = module.search_tracks

    def counting(db: Any, title: str, artist: str, **kwargs: Any) -> Any:
        calls.append((title, artist))
        return original(db, title, artist, **kwargs)

    monkeypatch.setattr(module, "search_tracks", counting)
    releases = [
        _release(5, _ARTIST, "Solo", "Album V1", ["Electronic"], [("Song V", None)]),
        _release(6, _ARTIST, "Solo", "Album V2", ["Jazz"], [("Song V", None)]),
    ]
    plays = [
        _play("Solo", "Song V", "Album V1", MINUTE),
        _play("Solo", "Song V", "Album V2", MINUTE),
    ]

    summary = _evaluate_synthetic(tmp_path, releases, plays)

    assert calls == [("Song V", "Solo")]
    assert summary["catalogue"]["songs_tagged"] == 1
    assert summary["catalogue"]["songs_conflicting"] == 0
    assert summary["baseline"] == {
        "songs": 1,
        "events": 2,
        "minutes": 2.0,
        "genres": {
            "Electronic": {"songs": 1, "minutes": 1.0},
            "Jazz": {"songs": 1, "minutes": 1.0},
        },
    }
    assert summary["untagged"]["after"] == {
        "untagged_events": 0,
        "untagged_minutes": 0.0,
        "untagged_albums": 0,
    }


def test_song_family_beats_artist_estimate_for_sibling_version(tmp_path: Path) -> None:
    """A sibling mix is found by song family before the seeded artist estimate.

    The improved pass estimates the artist's genre for the unmatched title. The
    song-family pass tags the same context from the sibling mix instead, and the
    summary counts only the contexts that are still estimates.
    """
    releases = [
        _release(1, 40, "Solo", "First", ["Rock"], [("Known", None)]),
        _release(2, 40, "Solo", "Second", ["Rock"], [("Other", None)]),
        _release(
            3,
            40,
            "Solo",
            "Singles",
            ["Electronic"],
            [("Glass Hour (Radio Edit)", None)],
        ),
    ]
    plays = [_play("Solo", "Glass Hour", "Nope Album", MINUTE)]
    history = tmp_path / "history"
    history.mkdir()
    (history / "Streaming_History_Audio_2023.json").write_text(
        json.dumps(plays), encoding="utf-8"
    )
    catalogue = _build_catalogue(
        tmp_path / "discogs.sqlite",
        releases,
        seed_table=True,
        seeds=[("Solo", 40)],
    )

    improved = evaluate(history, catalogue, improved=True)
    families = evaluate(history, catalogue, song_families=True)

    assert improved["artist_estimates"]["additional_songs"] == 1
    assert families["refinement"]["added_contexts_by_source"] == {
        "related_version_estimate": 1
    }
    assert families["artist_estimates"]["additional_songs"] == 0
    assert families["artist_estimates"]["combined_songs"] == 1
    assert families["artist_estimates"]["combined_minutes"] == 1.0


def test_lookup_with_year_is_accepted_and_ignored(
    workspace: dict[str, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    """Current lookups carry a year, which the report never surfaces."""
    workspace["lookup"].write_text(
        json.dumps(
            [
                {
                    "albumName": "Album L",
                    "artistName": "Solo",
                    "matched": True,
                    "ambiguous": False,
                    "genres": ["Ambient"],
                    "styles": [],
                    "year": 1999,
                }
            ]
        ),
        encoding="utf-8",
    )

    status, summary = _run(capsys, _args(workspace))

    assert status == 0
    assert summary == EXPECTED
