"""Exercise artist genre estimates from synthetic Discogs catalogue fixtures only."""

import gzip
import sqlite3
from pathlib import Path

from src.pipeline.discogs_artist_estimates import (
    MIN_FAMILIES,
    load_artist_genre_estimates,
)
from src.pipeline.discogs_catalogue import load_catalogue


def _release(
    release_id: int,
    artists: list[tuple[int, str]],
    title: str,
    genres: list[str],
    master_id: int | None = None,
    compilation: bool = False,
    styles: list[str] | None = None,
) -> str:
    """Build one synthetic ``<release>`` element.

    :param release_id: Release ID.
    :param artists: ``(artist_id, name)`` primary credits.
    :param title: Release title.
    :param genres: Genre names.
    :param master_id: Master ID, or None for no master.
    :param compilation: Whether to mark the format as a compilation.
    :param styles: Style names, never used for estimates.
    :return: XML text.
    """
    artist_xml = "".join(
        f"<artist><id>{artist_id}</id><name>{name}</name></artist>"
        for artist_id, name in artists
    )
    genre_xml = "".join(f"<genre>{genre}</genre>" for genre in genres)
    style_xml = "".join(f"<style>{style}</style>" for style in styles or [])
    descriptions = (
        "<descriptions><description>Compilation</description></descriptions>"
        if compilation
        else ""
    )
    master_xml = f"<master_id>{master_id}</master_id>" if master_id else ""
    return f"""<release id="{release_id}">
  <artists>{artist_xml}</artists>
  <title>{title}</title>
  <formats><format name="Vinyl">{descriptions}</format></formats>
  <genres>{genre_xml}</genres>
  <styles>{style_xml}</styles>
  {master_xml}
</release>"""


def _dump(tmp_path: Path, releases: list[str]) -> Path:
    """Write synthetic releases as a gzipped dump and load a catalogue file.

    :param tmp_path: Pytest temporary directory.
    :param releases: Release XML elements.
    :return: Path to the built catalogue database.
    """
    dump = tmp_path / "releases.xml.gz"
    text = (
        '<?xml version="1.0" encoding="UTF-8"?><releases>'
        + "".join(releases)
        + "</releases>"
    )
    with gzip.open(dump, "wt", encoding="utf-8") as stream:
        stream.write(text)
    path = tmp_path / "catalogue.db"
    with sqlite3.connect(path) as db:
        load_catalogue(db, {"releases": dump}, lambda: None)
    return path


def _estimates(path: Path, artist_ids: set[int]) -> dict[int, str]:
    """Run the estimate over a read-only connection to the catalogue.

    :param path: Catalogue database path.
    :param artist_ids: Artist IDs to estimate.
    :return: Estimates from the function under test.
    """
    db = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        return load_artist_genre_estimates(db, artist_ids)
    finally:
        db.close()


def test_unique_plurality_across_families_wins(tmp_path: Path) -> None:
    """Two Electronic master families beat one Rock family."""
    path = _dump(
        tmp_path,
        [
            _release(1, [(1, "Artist One")], "A", ["Rock"], master_id=10),
            _release(2, [(1, "Artist One")], "B", ["Electronic"], master_id=11),
            _release(3, [(1, "Artist One")], "C", ["Electronic"], master_id=12),
        ],
    )
    assert _estimates(path, {1}) == {1: "Electronic"}


def test_variants_of_one_master_do_not_add_votes(tmp_path: Path) -> None:
    """Three Rock variants of one master are one family, so they tie with one Electronic family."""
    path = _dump(
        tmp_path,
        [
            _release(1, [(1, "Artist One")], "A", ["Rock"], master_id=10),
            _release(2, [(1, "Artist One")], "A (Variant)", ["Rock"], master_id=10),
            _release(3, [(1, "Artist One")], "A (Repress)", ["Rock"], master_id=10),
            _release(4, [(1, "Artist One")], "B", ["Electronic"], master_id=11),
        ],
    )
    assert _estimates(path, {1}) == {}


def test_single_family_is_weak_evidence(tmp_path: Path) -> None:
    """One release, even with many variants of one master, is below the minimum."""
    assert MIN_FAMILIES == 2
    path = _dump(
        tmp_path,
        [_release(1, [(2, "Solo")], "Only", ["Jazz"], master_id=20)],
    )
    assert _estimates(path, {2}) == {}


def test_unmastered_releases_with_same_title_share_one_family(tmp_path: Path) -> None:
    """Unmastered releases with one title key vote once; a second family decides."""
    path = _dump(
        tmp_path,
        [
            _release(1, [(6, "Band Six")], "Echo", ["Folk"]),
            _release(2, [(6, "Band Six")], "Echo", ["Folk"]),
            _release(3, [(6, "Band Six")], "Dusk", ["Blues"], master_id=30),
            _release(4, [(6, "Band Six")], "Dawn", ["Folk"], master_id=31),
        ],
    )
    assert _estimates(path, {6}) == {6: "Folk"}


def test_split_releases_are_excluded(tmp_path: Path) -> None:
    """A split with another primary artist does not count toward either artist."""
    path = _dump(
        tmp_path,
        [
            _release(
                1, [(3, "Split A"), (9, "Split B")], "Split", ["Punk"], master_id=40
            ),
            _release(2, [(3, "Split A")], "Full", ["Jazz"], master_id=41),
            _release(3, [(3, "Split A")], "Full Two", ["Jazz"], master_id=42),
        ],
    )
    assert _estimates(path, {3, 9}) == {3: "Jazz"}


def test_various_and_compilation_releases_are_excluded(tmp_path: Path) -> None:
    """Various Artists and compilation-format releases give no evidence."""
    path = _dump(
        tmp_path,
        [
            _release(
                1, [(4, "Compiler")], "Mix 1", ["Pop"], master_id=50, compilation=True
            ),
            _release(
                2, [(4, "Compiler")], "Mix 2", ["Pop"], master_id=51, compilation=True
            ),
            _release(3, [(5, "Various Artists")], "Sampler", ["Pop"], master_id=52),
            _release(4, [(5, "Various Artists")], "Sampler 2", ["Pop"], master_id=53),
        ],
    )
    assert _estimates(path, {4, 5}) == {}


def test_styles_and_empty_genres_are_ignored(tmp_path: Path) -> None:
    """Styles never produce an estimate, and a release without genres adds nothing."""
    path = _dump(
        tmp_path,
        [
            _release(1, [(7, "Styled")], "S1", [], master_id=60, styles=["Techno"]),
            _release(2, [(7, "Styled")], "S2", [], master_id=61, styles=["Techno"]),
        ],
    )
    assert _estimates(path, {7}) == {}


def test_tie_is_omitted(tmp_path: Path) -> None:
    """Equal family counts for two genres produce no estimate."""
    path = _dump(
        tmp_path,
        [
            _release(1, [(8, "Tie")], "T1", ["Rock"], master_id=70),
            _release(2, [(8, "Tie")], "T2", ["Rock"], master_id=71),
            _release(3, [(8, "Tie")], "T3", ["Pop"], master_id=72),
            _release(4, [(8, "Tie")], "T4", ["Pop"], master_id=73),
        ],
    )
    assert _estimates(path, {8}) == {}


def test_only_requested_ids_are_returned(tmp_path: Path) -> None:
    """Artists outside the requested set are never estimated, and empty input is cheap."""
    path = _dump(
        tmp_path,
        [
            _release(1, [(10, "Ten")], "A", ["Soul"], master_id=80),
            _release(2, [(10, "Ten")], "B", ["Soul"], master_id=81),
        ],
    )
    assert _estimates(path, set()) == {}
    assert _estimates(path, {11}) == {}
    assert _estimates(path, {10}) == {10: "Soul"}


def test_query_is_read_only(tmp_path: Path) -> None:
    """The function runs on a read-only connection and makes no writes."""
    path = _dump(
        tmp_path,
        [
            _release(1, [(12, "RO")], "A", ["Soul"], master_id=90),
            _release(2, [(12, "RO")], "B", ["Soul"], master_id=91),
        ],
    )
    db = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        assert load_artist_genre_estimates(db, {12}) == {12: "Soul"}
        assert db.total_changes == 0
    finally:
        db.close()
