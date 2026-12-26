"""Measure which Discogs artists and track titles a listening history needs.

The scope is built in two steps that keep only what is needed in memory:

1. The history is loaded with :class:`Loader` and reduced to distinct credit
   names and title keys. Roles follow the pipeline conventions: the artist
   column is the main credit, and featured and remix credits come from the
   same parsing helpers the preprocessor uses. Credits are not dropped for
   being short.
2. The Discogs artists dump is streamed once. Only artists whose name or name
   variation matches a history name are kept as candidates, together with
   the explicit alias links between artist IDs. Full profiles are discarded.

A history name resolves to an artist ID only when the match is unique: first
by exact name or variation, then by the normalised key. Ambiguous or missing
names are reported in ``artist_keys`` for title-based fallback only. Explicit
aliases expand the selected IDs in both directions, transitively, and the
expansion never follows collaborators or group memberships.
"""

import gzip
import re
import xml.etree.ElementTree as ET
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd

from src.pipeline.column_map import COLUMN_MAP
from src.pipeline.discogs_catalogue_search import artist_key, song_key, title_key
from src.pipeline.loader import Loader
from src.pipeline.preprocessor import non_music_mask
from src.pipeline.text_utils import (
    extract_featured_artist,
    extract_remix_artist,
    normalise_quotes,
    normalise_remix_delimiters,
    remove_remaster_parentheses,
    split_featured_artists,
)


@dataclass(frozen=True)
class Scope:
    """The Discogs artists and title keys needed by one listening history.

    :param artist_ids: Discogs artist IDs resolved uniquely from history names,
        expanded through explicit aliases in both directions.
    :param artist_keys: Normalised keys of history names that did not resolve
        uniquely (missing or ambiguous). Use only for title-based fallback.
    :param title_keys: Normalised keys of distinct track titles in the history,
        built from the original titles.
    :param selected_names: Normalised name and variation keys of the selected
        artist IDs that were seen in the Discogs scan. This is a prefilter hint
        and can omit names of IDs reached only through alias expansion.
    :param resolved_names: Exact stripped history name to the Discogs artist ID
        it resolved to uniquely. Ambiguous and unresolved names are absent.
    :param report: Aggregate counts only. Names and titles are never included.
    :param history_names: Original credit names included in this private import.
    """

    artist_ids: set[int]
    artist_keys: set[str]
    title_keys: set[str]
    selected_names: set[str]
    resolved_names: dict[str, int] = field(default_factory=dict)
    report: dict[str, int] = field(default_factory=dict)
    history_names: set[str] = field(default_factory=set)


@dataclass
class _HistoryNames:
    """Distinct credit names per role and title keys taken from the listening history.

    :param names: Every distinct credit name, across all roles.
    :param roles: Distinct names per role: ``main``, ``featured`` and ``remix``.
    :param title_keys: Normalised keys of distinct track titles.
    :param rows: Number of music rows kept from the history.
    :param remix_fallbacks: Rows whose remixer came from the suffix fallback.
    """

    names: set[str] = field(default_factory=set)
    roles: dict[str, set[str]] = field(
        default_factory=lambda: {"main": set(), "featured": set(), "remix": set()}
    )
    title_keys: set[str] = field(default_factory=set)
    rows: int = 0
    remix_fallbacks: int = 0


@dataclass
class _ArtistIndex:
    """Candidate matches and alias links gathered from one streamed artists dump.

    :param exact_hits: History name to Discogs artist IDs with that exact name or variation.
    :param key_hits: Normalised history key to Discogs artist IDs with that key.
    :param keys_by_id: Normalised name keys of each matched Discogs artist ID.
    :param alias_graph: Undirected alias links between Discogs artist IDs.
    :param scanned: Number of artist records read from the dump.
    :param without_id: Artist records skipped because their ID was missing or invalid.
    """

    exact_hits: dict[str, set[int]] = field(default_factory=dict)
    key_hits: dict[str, set[int]] = field(default_factory=dict)
    keys_by_id: dict[int, set[str]] = field(default_factory=dict)
    alias_graph: dict[int, set[int]] = field(default_factory=dict)
    scanned: int = 0
    without_id: int = 0


def collect_scope(history: Path, artists: Path) -> Scope:
    """Build the Discogs scope for a listening history from an artists dump.

    :param history: Directory of Spotify streaming history JSON files, read by :class:`Loader`.
    :param artists: Path to the gzipped (or plain) Discogs artists XML dump.
    :return: The resolved :class:`Scope`. Only aggregate counts are in ``report``.
    :raises FileNotFoundError: When the history folder or the artists dump is missing.
    :raises ValueError: When the history has no music rows, the dump is unreadable,
        malformed, or contains no artist records.
    """
    _check_artists_path(artists)
    names = _read_history(history)
    if names.rows == 0:
        raise ValueError(
            f"No music listening rows found in {history}. Check that the folder "
            "holds Spotify streaming history JSON files with track names."
        )
    index = _scan_artists(artists, names.names)
    if index.scanned == 0:
        raise ValueError(
            f"The Discogs artists dump at {artists} contains no artist records."
        )
    resolution = _resolve_names(names.names, index)
    seeds = set(resolution["ids"])
    artist_ids = _expand_aliases(seeds, index.alias_graph)

    selected_names: set[str] = set()
    for artist_id in artist_ids:
        selected_names |= index.keys_by_id.get(artist_id, set())

    report = {
        "history_rows": names.rows,
        "distinct_titles": len(names.title_keys),
        "credits_main": len(names.roles["main"]),
        "credits_featured": len(names.roles["featured"]),
        "credits_remix": len(names.roles["remix"]),
        "remix_suffix_fallbacks": names.remix_fallbacks,
        "distinct_credit_names": len(names.names),
        "names_resolved_exact": resolution["exact"],
        "names_resolved_normalised": resolution["normalised"],
        "names_ambiguous": resolution["ambiguous"],
        "names_unresolved": resolution["unresolved"],
        "seed_artist_ids": len(seeds),
        "alias_expanded_ids": len(artist_ids) - len(seeds),
        "artist_ids": len(artist_ids),
        "discogs_artists_scanned": index.scanned,
        "discogs_artists_without_id": index.without_id,
        "discogs_candidate_artists": len(index.keys_by_id),
        "alias_links": sum(len(v) for v in index.alias_graph.values()) // 2,
    }
    return Scope(
        artist_ids=artist_ids,
        artist_keys=resolution["fallback_keys"],
        title_keys=names.title_keys,
        selected_names=selected_names,
        resolved_names=resolution["resolved"],
        report=report,
        history_names=names.names,
    )


def _check_artists_path(artists: Path) -> None:
    """Fail early with a clear message when the artists dump path is not a file.

    :param artists: Path to the Discogs artists dump.
    :return: None.
    :raises FileNotFoundError: When the path is not an existing file.
    """
    if not artists.is_file():
        raise FileNotFoundError(f"Discogs artists dump not found: {artists}")


# Words that name a version rather than a person, so "(Radio Remix)" is never a remixer.
_GENERIC_REMIX_WORDS = frozenset(
    {
        "original",
        "radio",
        "extended",
        "club",
        "dub",
        "instrumental",
        "acoustic",
        "live",
        "album",
        "single",
        "short",
        "long",
        "vocal",
        "clean",
        "explicit",
        "edit",
        "mix",
        "version",
        "main",
        "alternate",
        "alt",
        "full",
        "new",
        "remastered",
        "remaster",
        "re",
        "the",
        "a",
        "an",
        "and",
        "feat",
        "featuring",
        "with",
    }
)
_MAX_REMIXER_WORDS = 4
# "(Soulwax Remix)" or "(Remixed by Soulwax)"; the name is the explicit prefix.
_REMIX_SUFFIX_RE = re.compile(
    r"\((?:remixed\s+by\s+([^()]+)|([^()]+?)\s+remix)\)", re.IGNORECASE
)


def _remix_suffix_fallback(title: str) -> str | None:
    """Find a remixer named by an explicit remix suffix, without matching the history.

    Used only when the known-artist remix match finds nothing. The name must sit
    directly before the word "Remix" or follow "Remixed by". Generic version words
    such as "Original", "Radio" or "Extended" are rejected, and so are long names.
    The result is a raw candidate name that must still resolve against Discogs.

    :param title: Parsed track title with delimiters normalised.
    :return: The candidate remixer name, or None when no safe suffix is found.
    """
    for match in _REMIX_SUFFIX_RE.finditer(title):
        candidate = (match.group(1) or match.group(2) or "").strip()
        words = candidate.lower().split()
        if not words or len(words) > _MAX_REMIXER_WORDS:
            continue
        if all(word in _GENERIC_REMIX_WORDS for word in words):
            continue
        if any(word in _GENERIC_REMIX_WORDS for word in words[:1] + words[-1:]):
            continue
        return candidate
    return None


def _read_history(history: Path) -> _HistoryNames:
    """Reduce the listening history to distinct credit names and title keys.

    :param history: Directory of streaming history JSON files.
    :return: Distinct credit names per role, title keys, and the row count.
    """
    return listening_scope_inputs(Loader(history).load().raw_dataframe)


def listening_scope_inputs(raw: pd.DataFrame | None) -> _HistoryNames:
    """Collect the credit names and title keys that determine catalogue scope.

    :param raw: Raw listening history, before display-name normalisation.
    :return: Distinct private scope inputs and aggregate credit counts.
    """
    frame = _credit_frame(raw)
    result = _HistoryNames(rows=len(frame))
    if frame.empty:
        return result

    known = set(frame["artistName"])
    known_sorted = [
        (name, name.lower()) for name in sorted(known, key=len, reverse=True)
    ]
    parse_cache: dict[str, tuple[str | None, str | None, bool]] = {}
    for track in set(frame["trackName"]):
        result.title_keys.update((title_key(track), song_key(track)))
    for artist, track in zip(frame["artistName"], frame["trackName"], strict=True):
        parsed = _parsed_title(track)
        if parsed not in parse_cache:
            featured = extract_featured_artist(parsed)
            remixer = extract_remix_artist(parsed, known_sorted)
            used_fallback = remixer is None
            if used_fallback:
                remixer = _remix_suffix_fallback(parsed)
            parse_cache[parsed] = (
                featured,
                remixer,
                used_fallback and remixer is not None,
            )
        featured, remixer, used_fallback = parse_cache[parsed]
        result.names.add(artist)
        result.roles["main"].add(artist)
        for name in split_featured_artists(featured, known):
            result.names.add(name)
            result.roles["featured"].add(name)
        if remixer:
            result.names.add(remixer)
            result.roles["remix"].add(remixer)
        if used_fallback:
            result.remix_fallbacks += 1
    return result


def _credit_frame(raw: pd.DataFrame | None) -> pd.DataFrame:
    """Keep music rows with a non-blank artist and title, as the preprocessor does.

    :param raw: Raw DataFrame from :class:`Loader`, or None when nothing was loaded.
    :return: DataFrame with ``artistName`` and ``trackName`` string columns.
    """
    if raw is None or raw.empty:
        return pd.DataFrame(columns=["artistName", "trackName"])
    frame = raw.loc[~non_music_mask(raw)].rename(columns=COLUMN_MAP)
    for column in ("artistName", "trackName"):
        if column not in frame:
            frame[column] = None
    frame = frame.dropna(subset=["artistName", "trackName"])
    frame = frame[["artistName", "trackName"]].astype(str)
    frame["artistName"] = frame["artistName"].str.strip()
    frame = frame[(frame["artistName"] != "") & (frame["trackName"].str.strip() != "")]
    return frame.reset_index(drop=True)


def _parsed_title(track: str) -> str:
    """Normalise a title for role parsing only, mirroring the preprocessor order.

    The original title is kept for ``title_key``; this copy is used only to find
    featured and remix credits.

    :param track: Original track title.
    :return: Title with remix delimiters, quotes and remaster notes normalised.
    """
    return remove_remaster_parentheses(
        normalise_quotes(normalise_remix_delimiters(track))
    )


def _scan_artists(artists: Path, wanted: set[str]) -> _ArtistIndex:
    """Stream the artists dump once, keeping candidate matches and alias links only.

    :param artists: Gzipped or plain Discogs artists XML.
    :param wanted: Distinct history credit names.
    :return: The candidate index. Full artist profiles are not retained.
    """
    wanted_keys = {artist_key(name) for name in wanted}
    index = _ArtistIndex()
    try:
        for element in _iter_artists(artists):
            index.scanned += 1
            artist_id = _int(element.findtext("./id"))
            if artist_id is None:
                index.without_id += 1
                continue
            names = _artist_names(element)
            _record_candidate(index, artist_id, names, wanted, wanted_keys)
            _record_aliases(index, artist_id, element)
    except ET.ParseError as error:
        raise ValueError(
            f"The Discogs artists dump at {artists} is malformed XML: {error}"
        ) from error
    except (OSError, EOFError) as error:
        raise ValueError(
            f"The Discogs artists dump at {artists} could not be read "
            f"(is it a complete gzip file?): {error}"
        ) from error
    return index


def _record_candidate(
    index: _ArtistIndex,
    artist_id: int,
    names: list[str],
    wanted: set[str],
    wanted_keys: set[str],
) -> None:
    """Record exact and normalised matches between a Discogs artist and history names.

    :param index: Candidate index to update.
    :param artist_id: Discogs artist ID.
    :param names: Profile name and name variations, stripped and non-empty.
    :param wanted: Distinct history credit names.
    :param wanted_keys: Normalised keys of the history credit names.
    :return: None.
    """
    keys = {artist_key(name) for name in names}
    matched = False
    for name in names:
        if name in wanted:
            index.exact_hits.setdefault(name, set()).add(artist_id)
            matched = True
    for key in keys & wanted_keys:
        index.key_hits.setdefault(key, set()).add(artist_id)
        matched = True
    if matched:
        index.keys_by_id.setdefault(artist_id, set()).update(keys)


def _record_aliases(index: _ArtistIndex, artist_id: int, element: ET.Element) -> None:
    """Store explicit alias links for one artist as an undirected graph.

    Group memberships and collaborators are not aliases and are never read.

    :param index: Candidate index to update.
    :param artist_id: Discogs artist ID of the element.
    :param element: Parsed artist element.
    :return: None.
    """
    for alias in element.findall("./aliases/name"):
        alias_id = _int(alias.get("id"))
        if alias_id is None or alias_id == artist_id:
            continue
        index.alias_graph.setdefault(artist_id, set()).add(alias_id)
        index.alias_graph.setdefault(alias_id, set()).add(artist_id)


def _resolve_names(names: set[str], index: _ArtistIndex) -> dict:
    """Resolve each history name to a single Discogs artist ID where unambiguous.

    A name resolves by exact match first. If there is no unique exact match, it
    resolves by normalised key. Several candidates, or none, leave it unresolved.

    :param names: Distinct history credit names.
    :param index: Candidate index from the artists scan.
    :return: Dict with the seed ``ids``, the ``resolved`` name to ID map, counts
        per outcome and ``fallback_keys``.
    """
    result: dict = {
        "ids": set(),
        "resolved": {},
        "exact": 0,
        "normalised": 0,
        "ambiguous": 0,
        "unresolved": 0,
        "fallback_keys": set(),
    }
    for name in names:
        exact = index.exact_hits.get(name, set())
        if len(exact) == 1:
            (artist_id,) = exact
            result["ids"].add(artist_id)
            result["resolved"][name] = artist_id
            result["exact"] += 1
            continue
        key = artist_key(name)
        keyed = index.key_hits.get(key, set())
        if not exact and len(keyed) == 1:
            (artist_id,) = keyed
            result["ids"].add(artist_id)
            result["resolved"][name] = artist_id
            result["normalised"] += 1
            continue
        if len(exact) > 1 or len(keyed) > 1:
            result["ambiguous"] += 1
        else:
            result["unresolved"] += 1
        result["fallback_keys"].add(key)
    return result


def _expand_aliases(seeds: set[int], graph: dict[int, set[int]]) -> set[int]:
    """Expand seed IDs through explicit alias links, in both directions.

    Uses a visited set so cycles terminate. Only the alias graph is followed.

    :param seeds: Resolved Discogs artist IDs.
    :param graph: Undirected alias links between artist IDs.
    :return: Seed IDs plus every ID reachable from them through aliases.
    """
    selected = set(seeds)
    frontier = list(seeds)
    while frontier:
        current = frontier.pop()
        for neighbour in graph.get(current, ()):
            if neighbour not in selected:
                selected.add(neighbour)
                frontier.append(neighbour)
    return selected


def _iter_artists(path: Path) -> Iterator[ET.Element]:
    """Yield each top-level artist element and free it after the caller finishes.

    :param path: Gzipped or plain Discogs artists XML.
    :return: Iterator of parsed ``artist`` elements.
    """
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rb") as stream:
        root: ET.Element | None = None
        for event, element in ET.iterparse(stream, events=("start", "end")):
            if root is None:
                root = element
                continue
            if event == "end" and element.tag == "artist":
                yield element
                root.clear()


def _artist_names(element: ET.Element) -> list[str]:
    """Return the profile name and name variations of an artist element.

    :param element: Parsed artist element.
    :return: Stripped, non-empty names in document order.
    """
    texts = [element.findtext("./name")]
    texts += [node.text for node in element.findall("./namevariations/name")]
    return [text.strip() for text in texts if text and text.strip()]


def _int(value: str | None) -> int | None:
    """Parse a positive integer identifier, returning None when missing or invalid.

    :param value: Raw text or attribute value.
    :return: The integer, or None.
    """
    if value is None:
        return None
    text = value.strip()
    return int(text) if text.isdigit() else None
