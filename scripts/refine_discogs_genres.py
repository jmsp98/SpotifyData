"""Run an add-only genre evaluation from private frozen context decisions."""

import argparse
import json
import sqlite3
import sys
import time
from collections import Counter, defaultdict
from contextlib import closing
from pathlib import Path
from typing import Any

from scripts.evaluate_discogs_catalogue import _read_alias_graph, _read_seeds
from src.pipeline.discogs_artist_estimates import load_artist_genre_estimates
from src.pipeline.discogs_evaluation_matching import split_featured_title
from src.pipeline.discogs_evaluation_ranking import STATUS_NO_CANDIDATE
from src.pipeline.discogs_genre_fallback import artist_identities, song_family_genres


def _coverage(rows: list[dict[str, Any]]) -> dict[str, int | float]:
    tagged = [row for row in rows if row["genres"]]
    pairs = {(row["artist"], row["track"]) for row in tagged}
    return {
        "songs": len(pairs),
        "minutes": round(sum(row["minutes"] for row in tagged), 2),
    }


def refine(
    db: sqlite3.Connection,
    rows: list[dict[str, Any]],
    *,
    estimate_pairs: set[tuple[str, str]] | None = None,
) -> dict[str, Any]:
    """Add tags only to empty contexts and return full-history aggregate gains.

    :param db: Read-only Discogs catalogue.
    :param rows: Context decisions updated in place.
    :param estimate_pairs: Pairs without direct candidates. When omitted, use
        any recorded direct-match statuses in the supplied decisions.
    :return: Aggregate classification changes.
    """
    before = _coverage(rows)
    covered = {(r["artist"], r["track"]) for r in rows if r["genres"]}
    if estimate_pairs is None:
        estimate_pairs = {(r["artist"], r["track"]) for r in rows} - {
            (r["artist"], r["track"])
            for r in rows
            if r.get("status") not in (None, STATUS_NO_CANDIDATE)
        }
    pending: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        if not row["genres"]:
            pending[(row["artist"], row["track"])].append(row)
    seeds = _read_seeds(db) or {}
    aliases = _read_alias_graph(db)
    leads = {split_featured_title(name)[0] for name, _ in pending}
    profiles = artist_identities(db, leads - seeds.keys())
    identities = {
        name: seeds.get(
            name,
            (
                next(iter(profiles.get(name, ())), None)
                if len(profiles.get(name, ())) == 1
                else None
            ),
        )
        for name in leads
    }
    print(
        f"Checking {len(pending):,} songs: {len(pending.keys() & covered):,} partly classified, "
        f"{len(pending.keys() - covered):,} unclassified; "
        f"{sum(map(len, pending.values())):,} empty contexts.",
        file=sys.stderr,
        flush=True,
    )
    added = []
    estimate_queue = []
    started = last = time.monotonic()
    for index, ((artist, track), contexts) in enumerate(pending.items(), 1):
        lead, guests = split_featured_title(artist)
        seed = identities[lead]
        ids = {seed} | aliases.get(seed, set()) if seed is not None else None
        found, reason = song_family_genres(
            db, artist, track, {r["album"] for r in contexts}, ids
        )
        for row in contexts:
            decision = found.get(row["album"])
            if decision is not None:
                row["source"], row["genres"] = decision
                row.pop("refinement_status", None)
                added.append(row)
            else:
                row["refinement_status"] = reason
                if (
                    not found
                    and reason == "no_credible_song_family"
                    and seed is not None
                    and not guests
                    and (artist, track) in estimate_pairs
                ):
                    estimate_queue.append((row, seed))
        now = time.monotonic()
        if index == len(pending) or now - last >= 20:
            print(
                f"Checked {index:,}/{len(pending):,} songs ({now - started:.0f}s elapsed).",
                file=sys.stderr,
                flush=True,
            )
            last = now
    estimates = load_artist_genre_estimates(db, {seed for _, seed in estimate_queue})
    for row, seed in estimate_queue:
        if genre := estimates.get(seed):
            row["source"], row["genres"] = "artist_estimate", [genre]
            del row["refinement_status"]
            added.append(row)
    sources = Counter(row["source"] for row in added)
    return {
        "before": before,
        "after": _coverage(rows),
        "checked_songs": len(pending),
        "partly_classified_songs_checked": len(pending.keys() & covered),
        "added_contexts_by_source": dict(sources),
        "added_minutes_by_source": {
            source: round(sum(r["minutes"] for r in added if r["source"] == source), 2)
            for source in sorted(sources)
        },
    }


def main() -> None:
    """Validate the frozen baseline, then run the targeted pass read-only."""
    parser = argparse.ArgumentParser(description=__doc__)
    for flag in ("baseline", "expected", "catalogue", "decisions-out"):
        parser.add_argument(f"--{flag}", type=Path, required=True)
    args = parser.parse_args()
    with args.baseline.open(encoding="utf-8") as stream:
        baseline = json.load(stream)
    with args.expected.open(encoding="utf-8") as stream:
        expected = json.load(stream)
    if baseline.get("schema") != 1 or baseline["summary"] != expected:
        parser.error(
            "Frozen baseline does not reproduce the previous completed evaluation."
        )
    if args.decisions_out.exists():
        parser.error("--decisions-out must be a new file")
    rows = baseline["decisions"]
    before = _coverage(rows)
    if "after" in expected:
        totals = {key: expected["after"][key] for key in before}
    elif "refinement" in expected:
        totals = expected["refinement"]["after"]
    else:
        totals = {
            key: expected["artist_estimates"][f"combined_{key}"] for key in before
        }
    if before != totals:
        parser.error("Per-context decisions do not reconcile with the frozen totals.")
    original = {index: dict(row) for index, row in enumerate(rows) if row["genres"]}
    with closing(
        sqlite3.connect(args.catalogue.resolve().as_uri() + "?mode=ro", uri=True)
    ) as db:
        summary = refine(db, rows)
    if any(rows[index] != row for index, row in original.items()):
        raise RuntimeError("Previously classified contexts changed")
    summary["history"] = expected["history"]
    summary["preserved_contexts"] = len(original)
    for stage in ("before", "after"):
        summary[stage]["songs_percentage"] = round(
            100 * summary[stage]["songs"] / expected["history"]["distinct_songs"], 2
        )
        summary[stage]["minutes_percentage"] = round(
            100 * summary[stage]["minutes"] / expected["history"]["eligible_minutes"], 2
        )
    open_songs: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    now_covered = {(r["artist"], r["track"]) for r in rows if r["genres"]}
    for row in rows:
        pair = row["artist"], row["track"]
        if pair not in now_covered:
            open_songs[pair].append(row)
    remaining = sorted(
        open_songs.values(), key=lambda group: -sum(r["minutes"] for r in group)
    )
    with args.decisions_out.open("x", encoding="utf-8") as stream:
        json.dump(
            {
                "schema": 1,
                "summary": summary,
                "decisions": rows,
                "remaining_top_100": remaining[:100],
            },
            stream,
        )
    print(json.dumps(summary, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
