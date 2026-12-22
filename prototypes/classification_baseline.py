"""Local, synthetic-first adapter for the isolated classification evaluator.

No pipeline, lookup builder, or catalogue is invoked. Inputs and outputs may be
private; the aggregate report is not automatically safe to publish.
"""

import argparse
import json
import math
from pathlib import Path

import pandas as pd

from prototypes.classification_evaluation import (
    Context,
    Record,
    calculate_coverage,
    sample_songs,
)


def _text(value: object) -> str | None:
    if (
        value is None
        or value is pd.NA
        or (isinstance(value, float) and math.isnan(value))
    ):
        return None
    if not isinstance(value, str):
        raise ValueError("identity fields must be strings or null")
    return value if value.strip() else None


def _duration(value: object) -> int | None:
    if value is None or value is pd.NA:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError("durations must be numeric milliseconds or null")
    if math.isnan(value):
        return None
    if math.isinf(value):
        raise ValueError("infinite durations are not supported")
    if value != int(value):
        raise ValueError("fractional milliseconds are not supported by the evaluator")
    return int(value)


def adapt_records(rows: pd.DataFrame, lookup: list[dict]) -> list[Record]:
    """Adapt unexpanded preprocessed records and explicit lookup snapshot rows.

    :param rows: Unexpanded pipeline-shaped rows, including all desired durations.
    :param lookup: Snapshot rows keyed by albumName and artistName.
    :return: Private evaluator records; never safe to publish directly.
    """
    required = {"artistName", "trackName", "albumName", "msPlayed"}
    if not required.issubset(rows.columns):
        raise ValueError(
            "records require artistName, trackName, albumName and msPlayed"
        )
    if {"artist_role", "originalArtistName"} & set(rows.columns):
        raise ValueError("expanded artist rows are not supported")
    contexts: dict[tuple[str, str], Context] = {}
    for row in lookup:
        if not isinstance(row, dict):
            raise ValueError("lookup rows must be objects")
        if "artist_estimate" in row:
            raise ValueError("artist_estimate is not supported by this adapter")
        album, artist = _text(row.get("albumName")), _text(row.get("artistName"))
        if album is None or artist is None or (album, artist) in contexts:
            raise ValueError("lookup keys must be nonblank and unique")
        if not {"matched", "ambiguous", "genres", "styles"}.issubset(row):
            raise ValueError(
                "lookup rows require match, ambiguity and both label lists"
            )
        matched, ambiguous = row["matched"], row["ambiguous"]
        if matched is not True and matched is not False and matched is not None:
            raise ValueError("matched must be true, false or null")
        if ambiguous is not True and ambiguous is not False and ambiguous is not None:
            raise ValueError("ambiguous must be true, false or null")
        if matched is True and ambiguous is None:
            raise ValueError("matched rows require an explicit ambiguity flag")
        labels = []
        for field in ("genres", "styles"):
            value = row[field]
            if not isinstance(value, list) or any(
                not isinstance(label, str) or not label.strip() for label in value
            ):
                raise ValueError("label fields must be lists of nonblank strings")
            labels.append(frozenset(value))
        if matched is not True and (any(labels) or ambiguous is True):
            raise ValueError("labels or ambiguity require a matched result")
        scope = row.get("searched_scope")
        if scope is not None and (
            not isinstance(scope, str) or not scope.strip() or matched is not False
        ):
            raise ValueError("searched_scope requires an explicit no-candidate result")
        contexts[(album, artist)] = Context(
            album,
            available=matched is not None,
            match="matched" if matched is True else "none",
            genres=labels[0],
            styles=labels[1],
            ambiguous=ambiguous is True,
            searched_scope=scope,
        )

    records = []
    for row in rows.to_dict("records"):
        artist, track, album = (
            _text(row[field]) for field in ("artistName", "trackName", "albumName")
        )
        context = None
        if album is not None:
            context = contexts.get((album, artist), Context(album, available=False))
        records.append(
            Record(
                artist,
                track,
                _duration(row["msPlayed"]),
                context,
                _text(row.get("spotifyTrackURI")),
            )
        )
    return records


def baseline_report(records: list[Record], seed: int = 37, draws: int = 100) -> dict:
    """Produce counts and sample design without including sample identities.

    :param records: Private unexpanded evaluator records.
    :param seed: Reproducible sample seed.
    :param draws: Requested size of each sample.
    :return: Local aggregate report, not a disclosure guarantee.
    """
    sample = sample_songs(records, seed, draws)
    return {
        "scope": "supplied preprocessed records and lookup snapshot only",
        "coverage": {
            kind: calculate_coverage(records, kind) for kind in ("genre", "style")
        },
        "sampling": {
            "seed": seed,
            "draws_requested": draws,
            "frame_size": sample["frame_size"],
            "uniform_draws": len(sample["uniform_draws"]),
            "uniform_inclusion_probability": sample["uniform_inclusion_probability"],
            "weighted_draws": len(sample["weighted_draws"]),
            "weighted_distinct_songs": sample["weighted_distinct_songs"],
            "zero_time_songs": sample["zero_time_songs"],
            "overlap_songs": sample["overlap_songs"],
        },
    }


def main() -> None:
    """Read explicit JSON inputs and print a local aggregate report."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--records", type=Path, required=True)
    parser.add_argument("--lookup", type=Path, required=True)
    parser.add_argument("--seed", type=int, default=37)
    parser.add_argument("--draws", type=int, default=100)
    args = parser.parse_args()
    rows = json.loads(args.records.read_text(encoding="utf-8"))
    lookup = json.loads(args.lookup.read_text(encoding="utf-8"))
    if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
        raise ValueError("records must be a JSON array of objects")
    required = {"artistName", "trackName", "albumName", "msPlayed"}
    if any(not required.issubset(row) for row in rows):
        raise ValueError(
            "every record must contain artistName, trackName, albumName and msPlayed"
        )
    if not isinstance(lookup, list):
        raise ValueError("lookup must be a JSON array of objects")
    frame = (
        pd.DataFrame(rows)
        if rows
        else pd.DataFrame(columns=["artistName", "trackName", "albumName", "msPlayed"])
    )
    print(
        json.dumps(
            baseline_report(adapt_records(frame, lookup), args.seed, args.draws),
            indent=2,
            sort_keys=True,
        )
    )


if __name__ == "__main__":
    main()
