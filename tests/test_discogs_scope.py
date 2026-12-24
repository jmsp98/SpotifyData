"""Synthetic tests for the Discogs listening scope. All names are fictional."""

import gzip
import json
from pathlib import Path

import pytest

from src.pipeline.discogs_catalogue_search import title_key
from src.pipeline.discogs_scope import collect_scope


def _write_history(directory: Path, rows: list[tuple[str, str]]) -> Path:
    """Write synthetic streaming history rows as (artist, track) pairs.

    :param directory: Folder to hold the history directory.
    :param rows: Artist and track name pairs.
    :return: The history directory.
    """
    history = directory / "history"
    history.mkdir()
    records = [
        {
            "ts": "2024-01-01T00:00:00Z",
            "ms_played": 60000,
            "conn_country": "GB",
            "master_metadata_track_name": track,
            "master_metadata_album_artist_name": artist,
            "master_metadata_album_album_name": "Album",
        }
        for artist, track in rows
    ]
    (history / "Streaming_History_Audio_2024.json").write_text(
        json.dumps(records), encoding="utf-8"
    )
    return history


def _artist(
    artist_id: int,
    name: str,
    variations: tuple[str, ...] = (),
    aliases: tuple[tuple[int, str], ...] = (),
) -> str:
    """Render one synthetic Discogs artist element.

    :param artist_id: Discogs artist ID.
    :param name: Profile name.
    :param variations: Name variations (ANV).
    :param aliases: Alias (ID, name) pairs.
    :return: XML for one artist element.
    """
    names = "".join(f"<name>{v}</name>" for v in variations)
    alias_xml = "".join(f'<name id="{i}">{n}</name>' for i, n in aliases)
    return (
        f"<artist><id>{artist_id}</id><name>{name}</name>"
        f"<namevariations>{names}</namevariations>"
        f"<aliases>{alias_xml}</aliases>"
        '<groups><name id="999">Unrelated Group</name></groups></artist>'
    )


def _write_artists(path: Path, artists: list[str], *, gz: bool = True) -> Path:
    """Write a synthetic artists dump, gzipped by default.

    :param path: Destination file path.
    :param artists: Pre-rendered artist elements.
    :param gz: Whether to gzip the file.
    :return: The written path.
    """
    body = '<?xml version="1.0" encoding="UTF-8"?><artists>' + "".join(artists)
    body += "</artists>"
    if gz:
        with gzip.open(path, "wt", encoding="utf-8") as stream:
            stream.write(body)
    else:
        path.write_text(body, encoding="utf-8")
    return path


@pytest.fixture
def workspace(tmp_path: Path) -> Path:
    """Provide an isolated temporary workspace.

    :param tmp_path: Pytest temporary directory.
    :return: The workspace path.
    """
    return tmp_path


def test_exact_and_normalised_names_resolve_to_one_id(workspace: Path) -> None:
    """A unique exact name and a unique normalised variation both resolve."""
    history = _write_history(
        workspace, [("River Atlas", "Glass Tide"), ("the  DUNE  band", "Sand")]
    )
    artists = _write_artists(
        workspace / "artists.xml.gz",
        [
            _artist(10, "River Atlas"),
            _artist(20, "The Dune Band"),
        ],
    )

    scope = collect_scope(history, artists)

    assert scope.artist_ids == {10, 20}
    assert scope.artist_keys == set()
    assert title_key("Glass Tide") in scope.title_keys
    assert scope.report["names_resolved_exact"] == 1
    assert scope.report["names_resolved_normalised"] == 1


def test_titles_keep_featured_and_remix_credits_even_when_short(
    workspace: Path,
) -> None:
    """Featured and remix credits are collected, including short names."""
    history = _write_history(
        workspace,
        [
            ("Main Act", "Night (feat. Yo)"),
            ("Main Act", "Night (Ox Remix)"),
            # Remixers are matched against main artists in the history, as in the
            # preprocessor, so the short remixer must also appear as one.
            ("Ox", "Other Song"),
        ],
    )
    artists = _write_artists(
        workspace / "artists.xml.gz",
        [
            _artist(1, "Main Act"),
            _artist(2, "Yo"),
            _artist(3, "Ox"),
        ],
    )

    scope = collect_scope(history, artists)

    assert {1, 2, 3} <= scope.artist_ids
    assert scope.report["credits_featured"] == 1
    assert scope.report["credits_remix"] == 1
    assert scope.report["names_unresolved"] == 0


def test_homonym_is_ambiguous_and_not_selected(workspace: Path) -> None:
    """Two Discogs artists with the same name leave the name unresolved."""
    history = _write_history(workspace, [("Alex Ray", "Signal")])
    artists = _write_artists(
        workspace / "artists.xml.gz",
        [
            _artist(100, "Alex Ray"),
            _artist(101, "Alex Ray"),
        ],
    )

    scope = collect_scope(history, artists)

    assert scope.artist_ids == set()
    assert scope.artist_keys == {"alexray"}
    assert scope.report["names_ambiguous"] == 1
    assert scope.report["names_resolved_exact"] == 0


def test_alias_is_followed_in_both_directions_transitively(workspace: Path) -> None:
    """Selecting one end of an alias chain includes every linked ID."""
    history = _write_history(workspace, [("Forward Name", "Track")])
    artists = _write_artists(
        workspace / "artists.xml.gz",
        [
            _artist(1, "Forward Name", aliases=((2, "Middle"),)),
            _artist(2, "Middle", aliases=((3, "End"),)),
            _artist(3, "End"),
        ],
    )

    scope = collect_scope(history, artists)

    assert scope.artist_ids == {1, 2, 3}
    assert scope.report["alias_expanded_ids"] == 2


def test_alias_only_reverse_link_selects_the_listing_profile(workspace: Path) -> None:
    """History names only the aliased profile; its listing profile is included."""
    history = _write_history(workspace, [("Stage Name", "Track")])
    artists = _write_artists(
        workspace / "artists.xml.gz",
        [
            _artist(7, "Parent Profile", aliases=((8, "Stage Name"),)),
            _artist(8, "Stage Name"),
        ],
    )

    scope = collect_scope(history, artists)

    assert scope.artist_ids == {7, 8}
    assert scope.report["alias_expanded_ids"] == 1


def test_alias_cycles_terminate(workspace: Path) -> None:
    """A cyclic alias graph is expanded once and does not loop."""
    history = _write_history(workspace, [("Loop One", "Track")])
    artists = _write_artists(
        workspace / "artists.xml.gz",
        [
            _artist(1, "Loop One", aliases=((2, "Loop Two"),)),
            _artist(2, "Loop Two", aliases=((3, "Loop Three"), (1, "Loop One"))),
            _artist(3, "Loop Three", aliases=((1, "Loop One"),)),
        ],
    )

    scope = collect_scope(history, artists)

    assert scope.artist_ids == {1, 2, 3}


def test_group_membership_does_not_expand_scope(workspace: Path) -> None:
    """Groups listed under an artist are not followed."""
    history = _write_history(workspace, [("Solo Name", "Track")])
    artists = _write_artists(
        workspace / "artists.xml.gz",
        [_artist(5, "Solo Name"), _artist(999, "Unrelated Group")],
    )

    scope = collect_scope(history, artists)

    assert scope.artist_ids == {5}


def test_plain_xml_and_variation_names_are_read(workspace: Path) -> None:
    """Plain XML is accepted and name variations count as matches."""
    history = _write_history(workspace, [("Anv Only", "Track")])
    artists = _write_artists(
        workspace / "artists.xml",
        [_artist(42, "Canonical Name", variations=("Anv Only",))],
        gz=False,
    )

    scope = collect_scope(history, artists)

    assert scope.artist_ids == {42}
    assert "anvonly" in scope.selected_names


def test_report_contains_counts_only(workspace: Path) -> None:
    """The report has integer aggregates and no names or titles."""
    history = _write_history(workspace, [("Private Name", "Private Title")])
    artists = _write_artists(workspace / "artists.xml.gz", [_artist(1, "Private Name")])

    scope = collect_scope(history, artists)

    assert all(isinstance(value, int) for value in scope.report.values())
    assert "Private Name" not in json.dumps(scope.report)
    assert scope.report["history_rows"] == 1
    assert scope.report["discogs_artists_scanned"] == 1


def test_remix_suffix_fallback_resolves_non_main_remixer(workspace: Path) -> None:
    """An explicit "(Name Remix)" suffix names a remixer even when not a main artist."""
    history = _write_history(workspace, [("Main Act", "Night (Soulwax Remix)")])
    artists = _write_artists(
        workspace / "artists.xml.gz",
        [_artist(1, "Main Act"), _artist(2, "Soulwax")],
    )

    scope = collect_scope(history, artists)

    assert {1, 2} <= scope.artist_ids
    assert scope.resolved_names["Soulwax"] == 2
    assert scope.report["remix_suffix_fallbacks"] == 1
    assert scope.report["credits_remix"] == 1


def test_remix_suffix_fallback_rejects_generic_version_words(workspace: Path) -> None:
    """Generic version words are never treated as remixers."""
    history = _write_history(
        workspace,
        [
            ("Main Act", "Song (Radio Remix)"),
            ("Main Act", "Song (Extended Remix)"),
            ("Main Act", "Song (Original Remix)"),
        ],
    )
    artists = _write_artists(
        workspace / "artists.xml.gz",
        [_artist(1, "Main Act"), _artist(2, "Radio"), _artist(3, "Original")],
    )

    scope = collect_scope(history, artists)

    assert scope.artist_ids == {1}
    assert scope.report["credits_remix"] == 0
    assert scope.report["remix_suffix_fallbacks"] == 0


def test_remix_fallback_is_not_used_when_known_artist_matches(
    workspace: Path,
) -> None:
    """The known-artist remix match takes precedence over the suffix fallback."""
    history = _write_history(
        workspace,
        [("Main Act", "Night (Ox Remix)"), ("Ox", "Other Song")],
    )
    artists = _write_artists(
        workspace / "artists.xml.gz", [_artist(1, "Main Act"), _artist(3, "Ox")]
    )

    scope = collect_scope(history, artists)

    assert scope.resolved_names["Ox"] == 3
    assert scope.report["remix_suffix_fallbacks"] == 0


def test_role_counts_are_distinct_names(workspace: Path) -> None:
    """Repeated featured and remix credits count once per distinct name."""
    history = _write_history(
        workspace,
        [
            ("Main Act", "One (feat. Yo)"),
            ("Main Act", "Two (feat. Yo)"),
            ("Main Act", "Three (Ox Remix)"),
            ("Main Act", "Four (Ox Remix)"),
        ],
    )
    artists = _write_artists(workspace / "artists.xml.gz", [_artist(1, "Main Act")])

    scope = collect_scope(history, artists)

    assert scope.report["credits_main"] == 1
    assert scope.report["credits_featured"] == 1
    assert scope.report["credits_remix"] == 1
    assert scope.report["history_rows"] == 4


def test_resolved_names_keys_are_exact_seed_names(workspace: Path) -> None:
    """Only uniquely resolved names appear, keyed by the stripped raw name."""
    history = _write_history(
        workspace, [("River Atlas", "Glass"), ("the  DUNE  band", "Sand")]
    )
    artists = _write_artists(
        workspace / "artists.xml.gz",
        [
            _artist(10, "River Atlas"),
            _artist(20, "The Dune Band"),
            _artist(30, "Twin"),
            _artist(31, "Twin"),
        ],
    )

    scope = collect_scope(history, artists)

    assert scope.resolved_names == {"River Atlas": 10, "the  DUNE  band": 20}


def test_missing_artists_dump_raises_clear_error(workspace: Path) -> None:
    """A missing artists dump is reported by path."""
    history = _write_history(workspace, [("Name", "Track")])

    with pytest.raises(FileNotFoundError, match="artists dump not found"):
        collect_scope(history, workspace / "absent.xml.gz")


def test_empty_history_raises_clear_error(workspace: Path) -> None:
    """A history with no music rows fails instead of returning an empty scope."""
    history = _write_history(workspace, [])
    artists = _write_artists(workspace / "artists.xml.gz", [_artist(1, "Name")])

    with pytest.raises(ValueError, match="No music listening rows"):
        collect_scope(history, artists)


def test_dump_without_artists_raises_clear_error(workspace: Path) -> None:
    """A well-formed dump with no artist records is rejected."""
    history = _write_history(workspace, [("Name", "Track")])
    artists = _write_artists(workspace / "artists.xml.gz", [])

    with pytest.raises(ValueError, match="contains no artist records"):
        collect_scope(history, artists)


def test_malformed_dump_raises_clear_error(workspace: Path) -> None:
    """Truncated or malformed XML names the dump instead of a bare parser error."""
    history = _write_history(workspace, [("Name", "Track")])
    artists = workspace / "broken.xml"
    artists.write_text("<artists><artist><id>1</id>", encoding="utf-8")

    with pytest.raises(ValueError, match="malformed XML"):
        collect_scope(history, artists)


def test_artist_without_valid_id_is_counted_and_skipped(workspace: Path) -> None:
    """Artists with a missing or non-numeric ID are skipped and reported."""
    history = _write_history(workspace, [("Name", "Track")])
    artists = _write_artists(
        workspace / "artists.xml.gz",
        [
            "<artist><name>Name</name></artist>",
            "<artist><id>abc</id><name>Name</name></artist>",
            _artist(4, "Name"),
        ],
    )

    scope = collect_scope(history, artists)

    assert scope.artist_ids == {4}
    assert scope.report["discogs_artists_without_id"] == 2
