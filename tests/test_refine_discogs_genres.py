"""Regression tests for the add-only classification pass."""

import sqlite3
from unittest.mock import Mock

from scripts import refine_discogs_genres as refinement
from src.pipeline import discogs_genre_fallback as fallback


def test_artist_name_variation_maps_to_the_same_id() -> None:
    """Resolve a documented variation without merging it with other IDs."""
    with sqlite3.connect(":memory:") as db:
        db.execute("CREATE TABLE artists (id INTEGER, name TEXT, name_variations TEXT)")
        db.execute("INSERT INTO artists VALUES (3, 'Long Name', '[\"Short Name\"]')")
        assert fallback.artist_identities(db, {"Short Name"}) == {"Short Name": {3}}


def test_refine_only_reads_empty_contexts(monkeypatch) -> None:
    """The missing album of a partly tagged song can gain a genre."""
    rows = [
        dict(
            artist="Band",
            track="One",
            album="Known",
            minutes=5,
            genres=["Rock"],
            source="lookup",
        ),
        dict(artist="Band", track="One", album="Missing", minutes=3, genres=[]),
        dict(
            artist="Band",
            track="Two",
            album="Known",
            minutes=2,
            genres=["Jazz"],
            source="artist_estimate",
        ),
    ]
    match = Mock(return_value=({"Missing": ("related_version_estimate", ["Rock"])}, ""))
    monkeypatch.setattr(refinement, "song_family_genres", match)
    monkeypatch.setattr(refinement, "_read_seeds", lambda db: {"Band": 1})
    monkeypatch.setattr(refinement, "_read_alias_graph", lambda db: {})
    with sqlite3.connect(":memory:") as db:
        summary = refinement.refine(db, rows)
        match.assert_called_once_with(db, "Band", "One", {"Missing"}, {1})
    assert summary["partly_classified_songs_checked"] == 1
    assert summary["before"] == {"songs": 2, "minutes": 7}
    assert summary["after"] == {"songs": 2, "minutes": 10}
    assert rows[0]["source"] == "lookup"
    assert rows[2]["genres"] == ["Jazz"]


def test_related_version_uses_base_song_without_claiming_exact(monkeypatch) -> None:
    """An original can supply broad genre evidence for a named remix."""
    original = {
        "track_id": 1,
        "version": "Night Drive",
        "release_id": 1,
        "master_id": 1,
        "release": {"title": "Night Drive", "genres": ["Electronic"], "formats": []},
        "matched_artist_ids": [1],
        "evidence": ["artist_identity"],
        "artist_credits": [],
    }
    monkeypatch.setattr(
        fallback,
        "search_tracks",
        lambda db, title, *args, **kwargs: [original] if title == "nightdrive" else [],
    )
    with sqlite3.connect(":memory:") as db:
        db.execute("CREATE TABLE tracks (title_key TEXT)")
        result, _ = fallback.song_family_genres(
            db, "Band", "Night Drive - Club Remix", {"Night Drive"}, {1}
        )
        wrong_guest, _ = fallback.song_family_genres(
            db, "Band", "Night Drive (feat. Guest) - Club Remix", {"Night Drive"}, {1}
        )
    assert result == {"Night Drive": ("related_version_estimate", ["Electronic"])}
    assert not wrong_guest
