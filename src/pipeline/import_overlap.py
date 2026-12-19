"""Summarise possible overlap between in-memory history file contents.

This module does not read files, log input or change records. When called with
parsed rows, their digest must come from the exact bytes that were parsed.
"""

import hashlib
import json
import math
from collections import Counter, defaultdict
from collections.abc import Iterable
from itertools import combinations
from typing import Any

import pandas as pd

from src.pipeline.preprocessor import NON_MUSIC_FIELDS, non_music_mask


def summarise_import_overlap(file_contents: Iterable[bytes]) -> dict[str, Any]:
    """Summarise possible overlap in ordered, UTF-8 JSON history files.

    File numbers are one-based positions in the input, not filenames. Each file
    must contain a JSON array of objects. Invalid UTF-8, JSON or file structure
    raises an exception, including when there are fewer than two inputs. Empty
    arrays are valid but are not reported as identical files.

    The result contains ``files`` (file number and unassessed/unparseable row
    counts), ``identical_groups`` (lists of file numbers), and
    ``overlapping_pairs`` (file numbers, inclusive ISO 8601 UTC intersection,
    and pairwise candidate row count). Pairs within an identical group are not
    repeated. Candidate counts are not distinct-event or duplicate counts and
    must not be summed across pairs. No keys, digests or filenames are returned.
    Spans include all dated source rows, including excluded nonmusic. Known
    podcast and audiobook rows without a nonblank track are excluded from
    candidate and unassessed/unparseable counts. Other unassessed rows lack a
    parseable string timestamp, nonblank string artist and track names, or a
    finite numeric, non-boolean duration. Unparseable
    timestamps are also counted separately. String timestamps use pandas mixed
    parsing with UTC; timezone-naive timestamps are interpreted as UTC. This is
    not ISO-only validation and is stricter on types than the loader.

    :param file_contents: Exact bytes of each file, in caller-defined order
    :return: Privacy-limited aggregate overlap summary
    """
    return _summarise_parsed_import_overlap(
        (hashlib.sha256(content).hexdigest(), json.loads(content.decode("utf-8")))
        for content in file_contents
    )


def _validate_history_rows(rows: Any) -> None:
    """Reject anything other than a JSON array of objects."""
    if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
        raise ValueError("History file must contain an array of objects")


def _summarise_parsed_import_overlap(
    inputs: Iterable[tuple[str, Any]],
) -> dict[str, Any]:
    """Summarise ordered pairs of exact-byte SHA-256 digests and parsed rows."""
    files = []
    metadata = []
    digest_groups: dict[str, list[int]] = defaultdict(list)
    for number, (digest, rows) in enumerate(inputs, 1):
        _validate_history_rows(rows)
        if rows:
            digest_groups[digest].append(number)

        non_music = non_music_mask(
            pd.DataFrame.from_records(
                rows, columns=[*NON_MUSIC_FIELDS, "master_metadata_track_name"]
            )
        ).to_numpy()
        timestamps = pd.to_datetime(
            [row.get("ts") if isinstance(row.get("ts"), str) else None for row in rows],
            utc=True,
            format="mixed",
            errors="coerce",
        )
        valid_timestamps = timestamps[~timestamps.isna()]
        span = (
            (valid_timestamps.min(), valid_timestamps.max())
            if len(valid_timestamps)
            else None
        )
        keys: Counter[tuple[Any, ...]] = Counter()
        unassessed = 0
        for row, timestamp, excluded in zip(rows, timestamps, non_music):
            if excluded:
                continue
            values = (
                row.get("master_metadata_album_artist_name"),
                row.get("master_metadata_track_name"),
                row.get("ms_played"),
            )
            artist, track, duration = values
            if (
                pd.isna(timestamp)
                or not isinstance(artist, str)
                or not artist.strip()
                or not isinstance(track, str)
                or not track.strip()
                or isinstance(duration, bool)
                or not isinstance(duration, (int, float))
                or (isinstance(duration, float) and not math.isfinite(duration))
            ):
                unassessed += 1
                continue
            keys[(timestamp, *values)] += 1
        files.append(
            {
                "file": number,
                "unassessed_rows": unassessed,
                "unparseable_timestamps": int((timestamps.isna() & ~non_music).sum()),
            }
        )
        metadata.append((span, keys))

    identical_groups = [group for group in digest_groups.values() if len(group) > 1]
    identical_pairs = {
        pair for group in identical_groups for pair in combinations(group, 2)
    }
    overlapping_pairs = []
    for first, second in combinations(range(len(metadata)), 2):
        if (first + 1, second + 1) in identical_pairs:
            continue
        first_span, first_keys = metadata[first]
        second_span, second_keys = metadata[second]
        if first_span is None or second_span is None:
            continue
        start = max(first_span[0], second_span[0])
        end = min(first_span[1], second_span[1])
        if start <= end:
            overlapping_pairs.append(
                {
                    "files": [first + 1, second + 1],
                    "start_utc": start.isoformat(),
                    "end_utc": end.isoformat(),
                    "candidate_rows": sum((first_keys & second_keys).values()),
                }
            )
    return {
        "files": files,
        "identical_groups": identical_groups,
        "overlapping_pairs": overlapping_pairs,
    }
