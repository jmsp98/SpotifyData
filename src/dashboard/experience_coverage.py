"""Genre and style coverage of included listening, kept apart from any estimate.

Each listening record gets one mutually exclusive reason per Discogs field:
tagged, missing-identity, no-match, no-tags or unavailable. Ambiguity is a
separate flag and never changes the reason. Estimates are reported beside the
known totals and never added to them.
"""

import re
from collections.abc import Mapping
from dataclasses import dataclass

import numpy as np
import pandas as pd

from src.dashboard.genre_clock import _label_set, _usable_mask
from src.pipeline.constants import MIN_PLAY_MS

REASONS = ("tagged", "missing-identity", "no-match", "no-tags", "unavailable")
GAP_LIMIT = 5
ESTIMATE_LIMIT = 10
MIN_ALBUMS_FOR_ESTIMATE = 2
_YEAR = re.compile(r"^\d{4}$")


@dataclass(frozen=True)
class _Event:
    """One usable listening record with the fields coverage needs.

    :param artist: Unexpanded artist name, or None when blank
    :param track: Track name, or None when blank
    :param album: Album name, or None when blank
    :param year: UTC year of the play end timestamp
    :param minutes: Played minutes
    :param genres: Discogs genre labels carried by the play
    :param styles: Discogs style labels carried by the play
    :param ambiguous: Whether the Discogs lookup flagged the album as ambiguous
    :param matched: Discogs match flag, or None when no lookup result exists
    """

    artist: str | None
    track: str | None
    album: str | None
    year: int
    minutes: float
    genres: frozenset[str]
    styles: frozenset[str]
    ambiguous: bool
    matched: bool | None

    @property
    def play(self) -> bool:
        """Whether the record meets the dashboard's qualifying play threshold."""
        return self.minutes >= MIN_PLAY_MS / 60000

    @property
    def identity(self) -> bool:
        """Whether artist, track and album are all present.

        :return: True when the play has a complete album identity
        """
        return (
            self.artist is not None
            and self.track is not None
            and self.album is not None
        )

    @property
    def song_key(self) -> tuple[str, str] | None:
        """Artist and track key used for distinct songs, or None when incomplete.

        :return: (artist, track) or None
        """
        if self.artist is None or self.track is None:
            return None
        return (self.artist, self.track)


def _year(params: Mapping[str, str]) -> int | None:
    """Parse the optional four-digit year parameter.

    :param params: Request parameters; uses key year
    :return: Year, or None when absent or blank
    :raises ValueError: If the year is present but malformed
    """
    text = str(params.get("year") or "").strip()
    if not text:
        return None
    if not _YEAR.match(text):
        raise ValueError("year must be a whole number")
    return int(text)


def _text(value: object) -> str | None:
    """Return a non-blank string value, or None.

    :param value: Raw cell value
    :return: The string, unchanged, or None
    """
    if isinstance(value, str) and value.strip():
        return value
    return None


def _flag(value: object) -> bool | None:
    """Return a boolean cell as a bool, anything else as None.

    :param value: Raw cell value
    :return: True, False, or None when not a boolean
    """
    if isinstance(value, (bool, np.bool_)):
        return bool(value)
    return None


def _column(frame: pd.DataFrame, name: str) -> list:
    """Return a column as a list, or a list of None when the column is absent.

    :param frame: Usable records
    :param name: Column name
    :return: One value per row
    """
    if name in frame.columns:
        return frame[name].tolist()
    return [None] * len(frame)


def _events(records: pd.DataFrame) -> list[_Event]:
    """Build usable listening records without changing the input.

    A record is usable under the Taste rules (valid UTC timestamp, finite
    non-negative duration no greater than MAX_PLAY_MS).

    :param records: Included records, unexpanded
    :return: One event per usable record, in row order
    """
    usable, _ = _usable_mask(records)
    valid = records.loc[usable]
    if valid.empty:
        return []
    ends = pd.to_datetime(valid["timestamp"], utc=True, format="mixed", errors="coerce")
    durations = pd.to_numeric(valid["msPlayed"], errors="coerce").astype("float64")
    columns = {
        name: _column(valid, name)
        for name in (
            "artistName",
            "trackName",
            "albumName",
            "genres",
            "styles",
            "ambiguous",
            "matched",
        )
    }
    events = []
    for position, (milliseconds, year) in enumerate(zip(durations, ends.dt.year)):
        genres = columns["genres"][position]
        styles = columns["styles"][position]
        events.append(
            _Event(
                artist=_text(columns["artistName"][position]),
                track=_text(columns["trackName"][position]),
                album=_text(columns["albumName"][position]),
                year=int(year),
                minutes=milliseconds / 60000,
                genres=frozenset(_label_set(genres)),
                styles=frozenset(_label_set(styles)),
                ambiguous=_flag(columns["ambiguous"][position]) is True,
                matched=_flag(columns["matched"][position]),
            )
        )
    return events


def _tags(event: _Event, field: str) -> frozenset[str]:
    """Return the labels of one field carried by an event.

    :param event: Qualifying play
    :param field: genres or styles
    :return: Set of label names
    """
    return event.genres if field == "genres" else event.styles


def _reason(event: _Event, field: str) -> str:
    """Assign the single exclusive coverage reason for one field.

    Precedence: tagged, then missing-identity, unavailable (no lookup result),
    no-match, and finally no-tags for a matched album without labels in the field.

    :param event: Qualifying play
    :param field: genres or styles
    :return: One of REASONS
    """
    if _tags(event, field):
        return "tagged"
    if not event.identity:
        return "missing-identity"
    if event.matched is None:
        return "unavailable"
    if event.matched is False:
        return "no-match"
    return "no-tags"


def _artist_genres(all_events: list[_Event]) -> dict[str, str]:
    """Find artist credits whose unambiguous exact album tags agree on one genre.

    Evidence is taken from the full loaded history. An album is used only when
    every play of it is matched and unflagged as ambiguous and carries genres.
    An artist needs at least MIN_ALBUMS_FOR_ESTIMATE such albums, and all of
    their genres together must be exactly one. Credits are compared as written;
    identical credits are not proof that two artists are the same person.

    :param all_events: Qualifying plays across the whole history
    :return: Mapping of artist to its single agreed genre
    """
    albums: dict[tuple[str, str], set[str]] = {}
    blocked: set[tuple[str, str]] = set()
    for event in all_events:
        if event.artist is None or event.album is None:
            continue
        album_key = (event.artist, event.album)
        if event.ambiguous or event.matched is not True or not event.genres:
            blocked.add(album_key)
            continue
        if event.genres:
            albums.setdefault(album_key, set()).update(event.genres)
    by_artist: dict[str, dict[str, set[str]]] = {}
    for (artist, album), genres in albums.items():
        if (artist, album) not in blocked:
            by_artist.setdefault(artist, {})[album] = genres
    agreed = {}
    for artist, album_genres in by_artist.items():
        if len(album_genres) < MIN_ALBUMS_FOR_ESTIMATE:
            continue
        union = set().union(*album_genres.values())
        if len(union) == 1:
            agreed[artist] = next(iter(union))
    return agreed


def _estimates(
    window: list[_Event], all_events: list[_Event], tagged_songs: set[tuple[str, str]]
) -> tuple[list[dict], float, list[dict]]:
    """Estimate genre minutes for untagged songs by their artist's agreed genre.

    Estimates use each play's own minutes, only for songs with no tagged play in
    the window. They are not counted as tagged.

    :param window: Qualifying plays in the selected year, or all years
    :param all_events: Qualifying plays across the whole history, for evidence
    :param tagged_songs: Song keys with at least one tagged play in the window
    :return: Top estimated labels, total estimated minutes and leading estimated songs
    """
    agreed = _artist_genres(all_events)
    totals: dict[str, list] = {}
    songs: dict[tuple[str, str], list] = {}
    for event in window:
        key = event.song_key
        if key is None or key in tagged_songs or event.artist not in agreed:
            continue
        if event.minutes <= 0:
            continue
        entry = totals.setdefault(agreed[event.artist], [0.0, 0])
        entry[0] += event.minutes
        entry[1] += event.play
        song = songs.setdefault(key, [0.0, 0])
        song[0] += event.minutes
        song[1] += event.play
    ordered = sorted(totals.items(), key=lambda item: (-item[1][0], item[0]))
    estimates = [
        {"label": label, "minutes": float(minutes), "plays": int(plays)}
        for label, (minutes, plays) in ordered[:ESTIMATE_LIMIT]
    ]
    shown_labels = {entry["label"] for entry in estimates}
    ranked_songs = sorted(songs.items(), key=lambda item: (-item[1][0], *item[0]))
    songs_by_label: dict[str, list[dict]] = {label: [] for label in shown_labels}
    for (artist, track), (minutes, plays) in ranked_songs:
        label = agreed[artist]
        if label in songs_by_label and len(songs_by_label[label]) < GAP_LIMIT:
            songs_by_label[label].append(
                {
                    "kind": "song",
                    "artist": artist,
                    "track": track,
                    "label": label,
                    "minutes": minutes,
                    "plays": plays,
                }
            )
    return (
        estimates,
        float(sum(minutes for minutes, _ in totals.values())),
        [song for entry in estimates for song in songs_by_label[entry["label"]]],
    )


def _field_coverage(window: list[_Event], all_events: list[_Event], field: str) -> dict:
    """Summarise known coverage for one field, with estimates for genres only.

    A song is tagged when any of its plays in the window is tagged; its
    tagged minutes and plays still count per play. Gaps list the exact albums
    with at least one untagged play, most minutes first.

    :param window: Qualifying plays in the selected scope
    :param all_events: Qualifying plays across the whole history, for evidence
    :param field: genres or styles
    :return: Coverage payload for the field
    """
    reason_totals = {key: [0.0, 0] for key in REASONS}
    songs: set[tuple[str, str]] = set()
    tagged_songs: set[tuple[str, str]] = set()
    ambiguous_minutes = 0.0
    gaps: dict[tuple[str, str], list] = {}
    for event in window:
        reason = _reason(event, field)
        reason_totals[reason][0] += event.minutes
        reason_totals[reason][1] += event.play
        key = event.song_key
        if key is not None:
            songs.add(key)
        if reason == "tagged" and key is not None:
            tagged_songs.add(key)
        if event.ambiguous:
            ambiguous_minutes += event.minutes
        if reason != "tagged" and event.artist and event.album:
            entry = gaps.setdefault((event.artist, event.album), [0.0, 0])
            entry[0] += event.minutes
            entry[1] += event.play
    ranked_gaps = sorted(
        gaps.items(), key=lambda item: (-item[1][0], item[0][0], item[0][1])
    )[:GAP_LIMIT]
    payload = {
        "totals": {
            "minutes": float(sum(value[0] for value in reason_totals.values())),
            "plays": int(sum(value[1] for value in reason_totals.values())),
            "songs": len(songs),
        },
        "tagged": {
            "minutes": float(reason_totals["tagged"][0]),
            "plays": int(reason_totals["tagged"][1]),
            "songs": len(tagged_songs),
        },
        "reasons": [
            {"key": key, "minutes": float(value[0]), "plays": int(value[1])}
            for key, value in reason_totals.items()
        ],
        "ambiguousMinutes": float(ambiguous_minutes),
        "gaps": [
            {
                "kind": "album",
                "artist": artist,
                "album": album,
                "minutes": float(value[0]),
                "plays": int(value[1]),
            }
            for (artist, album), value in ranked_gaps
        ],
    }
    if field == "genres":
        estimates, estimated, estimated_songs = _estimates(
            window, all_events, tagged_songs
        )
    else:
        estimates, estimated, estimated_songs = [], 0.0, []
    payload["estimates"] = estimates
    payload["estimatedMinutes"] = estimated
    payload["estimatedSongs"] = estimated_songs
    return payload


def coverage(data: Mapping[str, object], params: Mapping[str, str]) -> dict:
    """Describe genre and style coverage for one year or all years.

    Reads data["records"] only and does not modify it. Totals, reasons and
    gaps use the selected scope (UTC end-year of the play, or all years when no
    year is given). Estimates are separate: genre estimates use the full loaded
    history as evidence and the scope only for the played minutes. Style
    estimates are never produced.

    :param data: Pipeline output; uses the records frame
    :param params: Optional text parameter year (YYYY)
    :return: Dictionary with year, and genres and styles coverage payloads
    :raises ValueError: If year is present but malformed
    """
    year = _year(params)
    records = data.get("records", pd.DataFrame())
    if not isinstance(records, pd.DataFrame):
        records = pd.DataFrame()
    all_events = _events(records)
    window = [event for event in all_events if year is None or event.year == year]
    return {
        "year": year,
        "genres": _field_coverage(window, all_events, "genres"),
        "styles": _field_coverage(window, all_events, "styles"),
    }
