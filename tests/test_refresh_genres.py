"""Verify the opt-in refresh against local synthetic history and Discogs dumps."""

import gzip
import json
from pathlib import Path

import pytest

from scripts import refresh_genres
from scripts.run_dashboard import _load_or_run_pipeline
from src.pipeline.discogs_enrichment import GENRE_SNAPSHOT


def _dump(kind: str, date: str = "20260101", genre: str = "Electronic") -> None:
    dumps = Path("data/discogs")
    dumps.mkdir(parents=True, exist_ok=True)
    contents = {
        "artists": "<artists><artist><id>1</id><name>Artist B</name></artist></artists>",
        "releases": f"""<releases><release id="10" status="Accepted">
          <artists><artist><id>1</id><name>Artist B</name></artist></artists>
          <title>Shared</title><genres><genre>{genre}</genre></genres>
          <tracklist><track><position>A1</position><title>Dance</title></track></tracklist>
        </release></releases>""",
    }
    with gzip.open(
        dumps / f"discogs_{date}_{kind}.xml.gz", "wt", encoding="utf-8"
    ) as stream:
        stream.write(contents[kind])


def test_refresh_reuses_catalogue_and_publishes_add_only_snapshot(
    history_dir: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _dump("artists")
    _dump("releases")
    assert refresh_genres.main(["--yes", "--minimum-free-gib", "0"]) == 0
    output = capsys.readouterr().out
    assert "Songs: 1 / 4 (25.0%)" in output
    assert "Plays: 1 / 3 (33.3%)" in output
    data = _load_or_run_pipeline(False, saved_discogs_only=True)
    dance = data["records"].set_index("trackName").loc["Dance (Mixer Remix)"]
    assert dance["genres"] == ["Electronic"]
    assert dance["genreSource"] == "related_version_estimate"

    def reject(*args, **kwargs):
        pytest.fail("Replayed listening must not rebuild or rematch")

    history = next(history_dir.glob("*.json"))
    events = json.loads(history.read_bytes())
    replay = dict(events[2], ts="2024-02-04T12:00:00Z")
    history.write_text(json.dumps([*events, replay]), encoding="utf-8")
    monkeypatch.setattr(refresh_genres, "_classify", reject)
    monkeypatch.setattr(refresh_genres.import_discogs, "main", reject)
    assert refresh_genres.main([]) == 0
    output = capsys.readouterr().out
    assert "Nothing new to classify" in output
    assert "Plays: 2 / 4 (50.0%)" in output


def test_launch_reminder_can_be_dismissed_and_new_dump_reminds_again(
    history_dir: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _dump("artists")
    _dump("releases")
    monkeypatch.setattr(refresh_genres.sys.stdin, "isatty", lambda: True)
    answers = []
    monkeypatch.setattr(
        refresh_genres, "_confirm", lambda prompt: answers.append(prompt)
    )
    assert refresh_genres.main(["--on-launch"]) == 0
    assert refresh_genres.main(["--on-launch"]) == 0
    assert len(answers) == 1
    assert not GENRE_SNAPSHOT.exists()
    _dump("releases", "20260201")
    assert refresh_genres.main(["--on-launch"]) == 0
    assert "matching releases and artists dumps" in capsys.readouterr().out
    assert len(answers) == 1
    _dump("artists", "20260201")
    assert refresh_genres.main(["--on-launch"]) == 0
    assert len(answers) == 2
    dismissal = GENRE_SNAPSHOT.with_name(GENRE_SNAPSHOT.name + ".reminder")
    dismissal.write_text("invalid JSON", encoding="utf-8")
    assert refresh_genres.main(["--on-launch"]) == 0
    assert len(answers) == 3


def test_failed_refresh_does_not_replace_snapshot(
    history_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _dump("artists")
    _dump("releases")
    assert refresh_genres.main(["--yes", "--minimum-free-gib", "0"]) == 0
    saved = GENRE_SNAPSHOT.read_bytes()
    monkeypatch.setattr(refresh_genres, "_matcher_revision", lambda: "new rules")

    def fail(*args):
        raise ValueError("Synthetic matching failure")

    monkeypatch.setattr(refresh_genres, "_classify", fail)
    assert refresh_genres.main([]) == 1
    assert GENRE_SNAPSHOT.read_bytes() == saved


def test_new_artist_offers_rebuild_and_publication_failure_keeps_old_catalogue(
    history_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _dump("artists")
    _dump("releases")
    args = ["--yes", "--minimum-free-gib", "0"]
    assert refresh_genres.main(args) == 0
    saved = GENRE_SNAPSHOT.read_bytes()
    dumps = Path("data/discogs")
    catalogues = set(dumps.glob("*.sqlite"))
    assert len(catalogues) == 1
    original_catalogue = next(iter(catalogues))

    history = next(history_dir.glob("*.json"))
    events = json.loads(history.read_bytes())
    new_play = dict(events[2], master_metadata_album_artist_name="New Artist")
    history.write_text(json.dumps([*events, new_play]), encoding="utf-8")
    monkeypatch.setattr(refresh_genres.sys.stdin, "isatty", lambda: True)
    prompts = []
    monkeypatch.setattr(
        refresh_genres, "_confirm", lambda prompt: prompts.append(prompt)
    )
    assert refresh_genres.main(["--on-launch"]) == 0
    assert len(prompts) == 1
    assert GENRE_SNAPSHOT.read_bytes() == saved
    assert set(dumps.glob("*.sqlite")) == catalogues

    publish = refresh_genres._publish

    def fail(path, payload):
        assert path == GENRE_SNAPSHOT
        assert len(set(dumps.glob("*.sqlite")) - catalogues) == 1
        raise OSError("Synthetic publication failure")

    monkeypatch.setattr(refresh_genres, "_publish", fail)
    assert refresh_genres.main(args) == 1
    assert GENRE_SNAPSHOT.read_bytes() == saved
    assert set(dumps.glob("*.sqlite")) == catalogues
    genres = _load_or_run_pipeline(False, saved_discogs_only=True)["records"]["genres"]
    assert ["Electronic"] in genres.tolist()

    monkeypatch.setattr(refresh_genres, "_publish", publish)
    assert refresh_genres.main(args) == 0
    assert GENRE_SNAPSHOT.read_bytes() != saved
    assert not original_catalogue.exists()
    assert len(list(dumps.glob("*.sqlite"))) == 1


def test_new_dump_does_not_replace_an_accepted_genre(history_dir: Path) -> None:
    """Rebuilding can change the evidence without replacing saved positive decisions."""
    _dump("artists")
    _dump("releases")
    args = ["--yes", "--minimum-free-gib", "0"]
    assert refresh_genres.main(args) == 0
    previous = json.loads(GENRE_SNAPSHOT.read_bytes())

    _dump("artists", "20260201")
    _dump("releases", "20260201", genre="Rock")
    assert refresh_genres.main(args) == 0
    updated = json.loads(GENRE_SNAPSHOT.read_bytes())
    assert previous["revision"] != updated["revision"]
    assert [row["genres"] for row in updated["decisions"] if row["genres"]] == [
        ["Electronic"]
    ]


def test_new_scope_without_dumps_is_not_recorded_as_a_no_match(
    history_dir: Path,
) -> None:
    _dump("artists")
    _dump("releases")
    args = ["--yes", "--minimum-free-gib", "0"]
    assert refresh_genres.main(args) == 0
    (Path("data/discogs") / "discogs_20260101_artists.xml.gz").unlink()

    history = next(history_dir.glob("*.json"))
    events = json.loads(history.read_bytes())
    new_play = dict(events[2], master_metadata_track_name="A New Song")
    history.write_text(json.dumps([*events, new_play]), encoding="utf-8")
    assert refresh_genres.main(args) == 0
    snapshot = json.loads(GENRE_SNAPSHOT.read_bytes())
    assert snapshot["catalogue_out_of_scope"]
    row = next(row for row in snapshot["decisions"] if row["track"] == "A New Song")
    assert "checked" not in row

    _dump("artists")
    assert refresh_genres.main(args) == 0
    snapshot = json.loads(GENRE_SNAPSHOT.read_bytes())
    assert not snapshot["catalogue_out_of_scope"]
    row = next(row for row in snapshot["decisions"] if row["track"] == "A New Song")
    assert row["checked"] == snapshot["revision"]


def test_first_refresh_can_seed_accepted_private_decisions(history_dir: Path) -> None:
    """The cutover preserves a validated decision even when releases disagree."""
    _dump("artists")
    _dump("releases")
    seed = Path("accepted.json")
    seed.write_text(
        json.dumps(
            {
                "schema": 1,
                "decisions": [
                    {
                        "artist": "Artist B",
                        "track": "Dance - Mixer Remix",
                        "album": "Shared",
                        "genres": ["Jazz"],
                        "source": "track",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    assert (
        refresh_genres.main(["--yes", "--minimum-free-gib", "0", "--seed", str(seed)])
        == 0
    )
    rows = json.loads(GENRE_SNAPSHOT.read_bytes())["decisions"]
    assert [row["genres"] for row in rows if row["genres"]] == [["Jazz"]]
