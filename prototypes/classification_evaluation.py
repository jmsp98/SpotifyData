"""Synthetic-only, in-memory classification evaluation; no data loading or I/O.

Song keys are provisional (artist, track), not verified recording identities.
Callers must supply fabricated inputs, including independently specified reviews.
"""

from collections import Counter, defaultdict
from dataclasses import dataclass
from math import log, sqrt
from random import Random
from typing import Literal

SongKey = tuple[str, str]
LabelType = Literal["genre", "style"]
Match = Literal["none", "unresolved", "matched"]
ReviewMatch = Literal["confirmed", "rejected", "unresolved"]


@dataclass(frozen=True)
class Context:
    """One fabricated album context and its lookup result.

    ``retained`` means a prior result exists even if the lookup is now incomplete.
    An unresolved candidate is never implicitly a match or a labelled result.
    """

    name: str
    eligible: bool = True
    available: bool = True
    retained: bool = False
    match: Match = "none"
    genres: frozenset[str] = frozenset()
    styles: frozenset[str] = frozenset()
    ambiguous: bool = False
    artist_estimate: bool = False
    stale: bool = False
    searched_scope: str | None = None

    def __post_init__(self) -> None:
        if self.match not in {"none", "unresolved", "matched"}:
            raise ValueError("invalid match state")
        if (self.genres or self.styles) and self.match != "matched":
            raise ValueError("labels require a matched result")
        if self.match != "none" and not (self.retained or self.available):
            raise ValueError("an unavailable lookup requires a retained result")
        if not self.eligible and (self.match != "none" or self.retained):
            raise ValueError("ineligible contexts cannot have lookup results")
        if self.searched_scope is not None and (
            not isinstance(self.searched_scope, str)
            or not self.searched_scope.strip()
            or self.match != "none"
            or not (self.available or self.retained)
            or not self.eligible
        ):
            raise ValueError("searched scope requires an available no-candidate result")


@dataclass(frozen=True)
class Record:
    """A single unexpanded fabricated listening record, with milliseconds."""

    artist: str | None
    track: str | None
    duration_ms: int | None
    context: Context | None = None
    uri: str | None = None
    music: bool = True


@dataclass(frozen=True)
class Reference:
    """Independent context review; None labels and unresolved match mean abstain."""

    match: ReviewMatch
    genres: frozenset[str] | None
    styles: frozenset[str] | None
    relevant_candidate: bool | None = None
    candidate_found: bool | None = None

    def __post_init__(self) -> None:
        if self.match not in {"confirmed", "rejected", "unresolved"}:
            raise ValueError("invalid review match state")
        if self.relevant_candidate is not True and self.candidate_found is not None:
            raise ValueError("candidate recall requires an established candidate")


@dataclass(frozen=True)
class SongReview:
    """All reviewed contexts and an explicit song-level identity decision."""

    contexts: dict[str, Reference]
    identity_resolved: bool


def _labels(context: Context | None, kind: LabelType) -> frozenset[str]:
    if kind not in ("genre", "style"):
        raise ValueError("label type must be genre or style")
    if context is None:
        return frozenset()
    return context.genres if kind == "genre" else context.styles


def _excluded(record: Record) -> str | None:
    if not record.music:
        return "non_music"
    if not record.artist or not record.artist.strip():
        return "missing_artist"
    if not record.track or not record.track.strip():
        return "missing_track"
    duration = record.duration_ms
    if type(duration) is not int or duration < 0:
        return "invalid_duration"
    if duration > 3_600_000:
        return "over_one_hour"
    return None


def _group(records: list[Record]) -> tuple[dict[SongKey, list[Record]], Counter[str]]:
    songs: dict[SongKey, list[Record]] = defaultdict(list)
    exclusions: Counter[str] = Counter()
    contexts: dict[tuple[str, str], Context] = {}
    for record in records:
        reason = _excluded(record)
        if reason:
            exclusions[reason] += 1
            continue
        assert record.artist is not None and record.track is not None
        key = (record.artist, record.track)
        if record.context is not None:
            context_key = (record.artist, record.context.name)
            if context_key in contexts and contexts[context_key] != record.context:
                raise ValueError(
                    "inconsistent results for the same album-artist context"
                )
            contexts[context_key] = record.context
        songs[key].append(record)
    return dict(songs), exclusions


def _ratio(numerator: int, denominator: int) -> dict[str, int | float | None]:
    return {
        "numerator": numerator,
        "denominator": denominator,
        "value": numerator / denominator if denominator else None,
    }


def _state(context: Context | None, kind: LabelType) -> str:
    if context is None:
        return "missing_album"
    if not context.eligible:
        return "not_eligible"
    if not context.available and not context.retained:
        return "unavailable_or_incomplete"
    if context.match == "none":
        return (
            "no_candidate_in_searched_scope"
            if context.searched_scope is not None
            else "search_outcome_unknown"
        )
    if context.match == "unresolved":
        return "candidates_unresolved"
    return "matched_with_labels" if _labels(context, kind) else "matched_without_labels"


def calculate_coverage(records: list[Record], kind: LabelType) -> dict:
    """Count synthetic records once, plus song and context coverage denominators.

    :param records: Unexpanded fabricated records, not private history.
    :param kind: Independently evaluate genre or style.
    :return: Labelled coverage by flag, exclusions and context states.
    """
    _labels(None, kind)
    songs, exclusions = _group(records)
    eligible = [record for group in songs.values() for record in group]
    plays = [record for record in eligible if record.duration_ms >= 30_000]
    coverage = {}
    for category in ("any", "unambiguous", "ambiguous", "artist_estimate"):

        def included(record: Record) -> bool:
            context = record.context
            return bool(
                context
                and _labels(context, kind)
                and (
                    category == "any"
                    or (category == "unambiguous" and not context.ambiguous)
                    or (category == "ambiguous" and context.ambiguous)
                    or (category == "artist_estimate" and context.artist_estimate)
                )
            )

        labelled = [record for record in eligible if included(record)]
        coverage[category] = {
            "songs": _ratio(
                sum(
                    any(included(record) for record in group)
                    for group in songs.values()
                ),
                len(songs),
            ),
            "records": _ratio(len(labelled), len(eligible)),
            "plays": _ratio(sum(included(record) for record in plays), len(plays)),
            "milliseconds": _ratio(
                sum(record.duration_ms for record in labelled),
                sum(record.duration_ms for record in eligible),
            ),
        }
    contexts = {
        (key[0], record.context.name): record.context
        for key, group in songs.items()
        for record in group
        if record.context is not None
    }
    states: Counter[str] = Counter(
        _state(context, kind) for context in contexts.values()
    )
    flags: Counter[str] = Counter()
    for context in contexts.values():
        if context is not None:
            state = _state(context, kind)
            for flag in ("ambiguous", "artist_estimate", "stale", "retained"):
                if getattr(context, flag):
                    flags[f"{state}:{flag}"] += 1
            if context.retained and context.stale:
                flags[f"{state}:retained_stale"] += 1
            if context.retained and not context.available:
                flags[f"{state}:retained_incomplete"] += 1
    short_only = 0
    partial = 0
    conflicting = 0
    for group in songs.values():
        sets = {_labels(record.context, kind) for record in group}
        short_only += all(record.duration_ms < 30_000 for record in group)
        partial += frozenset() in sets and len(sets) > 1
        conflicting += len(sets - {frozenset()}) > 1
    return {
        "raw_records": len(records),
        "excluded_by_first_reason": dict(exclusions),
        "eligible_records": len(eligible),
        "labelled": coverage,
        "interpretation": {
            "unambiguous": (
                "Labelled contexts with ambiguous=false; not verified identity or "
                "a confidence level. May include stale, retained or artist-estimated results."
            ),
            "no_candidate_in_searched_scope": (
                "A caller-asserted completed search scope, not independently verified "
                "or evidence of source absence; stale or retained results may be historical."
            ),
        },
        "short_only_songs": short_only,
        "partly_classified_songs": partial,
        "conflicting_label_songs": conflicting,
        "missing_album_records": sum(record.context is None for record in eligible),
        "artists_with_missing_album_records": len(
            {record.artist for record in eligible if record.context is None}
        ),
        "missing_uri_records": sum(not record.uri for record in eligible),
        "distinct_available_uris": len(
            {record.uri for record in eligible if record.uri}
        ),
        "context_states": dict(states),
        "context_flags_by_state": dict(flags),
    }


def sample_songs(records: list[Record], seed: int, draws: int = 100) -> dict:
    """Draw uniform songs without replacement and time-weighted draws with replacement.

    :param records: Unexpanded fabricated records.
    :param seed: Reproducible integer seed; retain locally with the frame.
    :param draws: Maximum uniform songs and number of weighted draws.
    :return: Ordered frame, draws, probabilities and overlap; repeats are retained.
    """
    if type(draws) is not int or draws < 0 or type(seed) is not int:
        raise ValueError("draws must be non-negative and seed must be an integer")
    songs, _ = _group(records)
    frame = sorted(songs)
    uniform_count = min(draws, len(frame))
    uniform = Random(f"{seed}:uniform").sample(frame, uniform_count)
    times = {key: sum(record.duration_ms for record in songs[key]) for key in frame}
    total = sum(times.values())
    rng = Random(f"{seed}:weighted")
    weighted: list[SongKey] = []
    if total:
        for _ in range(draws):
            choice = rng.randrange(total)
            for key in frame:
                choice -= times[key]
                if choice < 0:
                    weighted.append(key)
                    break
    return {
        "seed": seed,
        "frame": frame,
        "frame_size": len(frame),
        "uniform_draws": uniform,
        "uniform_inclusion_probability": uniform_count / len(frame) if frame else None,
        "weighted_draws": weighted,
        "weighted_draw_probabilities": {
            key: times[key] / total if total else None for key in frame
        },
        "zero_time_songs": sum(value == 0 for value in times.values()),
        "weighted_distinct_songs": len(set(weighted)),
        "overlap_songs": len(set(uniform) & set(weighted)),
    }


def evaluate_reviews(
    records: list[Record], reviews: dict[SongKey, SongReview], kind: LabelType
) -> dict:
    """Evaluate synthetic song unions and separate equally weighted contexts.

    Only complete, identity-resolved song references with resolved reviewer match
    outcomes contribute to label metrics. An unresolved pipeline match can still be
    scored against a resolved review. Context metrics also exclude unresolved song
    identities. This is descriptive for the supplied set, not a population estimate.

    :param records: Unexpanded fabricated records.
    :param reviews: Independently fabricated reviews keyed by provisional song.
    :param kind: Genre or style.
    :return: Raw micro counts, per-song counts, context ratios and abstentions.
    """
    _labels(None, kind)
    songs, _ = _group(records)
    if set(reviews) - set(songs):
        raise ValueError("review contains a song outside the frame")
    counts: Counter[str] = Counter()
    per_song: dict[SongKey, dict[str, int]] = {}
    for key, group in songs.items():
        review = reviews.get(key)
        contexts = {
            record.context.name: record.context
            for record in group
            if record.context is not None
        }
        if review is None:
            counts["unreviewed_songs"] += 1
            continue
        if set(review.contexts) - set(contexts):
            raise ValueError("review contains an unknown context")
        for name, reference in review.contexts.items():
            context = contexts[name]
            if not review.identity_resolved:
                if context.match == "matched":
                    counts["identity_unresolved_asserted_context_matches"] += 1
                if reference.relevant_candidate is True:
                    counts["identity_unresolved_relevant_candidates"] += 1
                continue
            if context.match == "matched":
                if reference.match == "unresolved":
                    counts["unresolved_asserted_context_matches"] += 1
                else:
                    counts["reviewed_asserted_context_matches"] += 1
                    counts["confirmed_asserted_context_matches"] += (
                        reference.match == "confirmed"
                    )
            if reference.relevant_candidate is True:
                if reference.candidate_found is None:
                    counts["candidate_search_unresolved"] += 1
                else:
                    counts["reviewed_relevant_candidates"] += 1
                    counts["found_relevant_candidates"] += reference.candidate_found
        references = [getattr(ref, kind + "s") for ref in review.contexts.values()]
        complete = (
            review.identity_resolved
            and all(record.context is not None for record in group)
            and set(review.contexts) == set(contexts)
            and all(ref.match != "unresolved" for ref in review.contexts.values())
            and all(labels is not None for labels in references)
        )
        if not complete:
            counts["unresolved_reference_songs"] += 1
            continue
        predicted = set().union(
            *(_labels(context, kind) for context in contexts.values())
        )
        truth = set().union(*references)
        result = {
            "true_positive": len(predicted & truth),
            "false_positive": len(predicted - truth),
            "false_negative": len(truth - predicted),
            "predicted_labels": len(predicted),
            "reference_labels": len(truth),
        }
        per_song[key] = result
        counts.update(result)
        counts["resolved_reference_songs"] += 1
    tp = counts["true_positive"]
    return {
        "frame_songs": len(songs),
        "comparison_frame": {
            key: sorted(
                (
                    record.context is not None,
                    record.context.name if record.context else "",
                    record.duration_ms,
                    record.uri is not None,
                    record.uri or "",
                )
                for record in group
            )
            for key, group in songs.items()
        },
        "comparison_reviews": {
            key: (review.identity_resolved, tuple(sorted(review.contexts.items())))
            for key, review in reviews.items()
        },
        "label_type": kind,
        "counts": dict(counts),
        "micro_precision": _ratio(tp, tp + counts["false_positive"]),
        "micro_recall": _ratio(tp, tp + counts["false_negative"]),
        "context_match_precision": _ratio(
            counts["confirmed_asserted_context_matches"],
            counts["reviewed_asserted_context_matches"],
        ),
        "candidate_recall_in_reviewed_scope": _ratio(
            counts["found_relevant_candidates"], counts["reviewed_relevant_candidates"]
        ),
        "per_song": per_song,
    }


def compare_paired(before: dict, after: dict) -> dict:
    """Compare resolved per-song synthetic label counts on identical song keys.

    The eligible record frame and reviews must match; pipeline lookup states and
    predictions may change between runs.

    :param before: Output of evaluate_reviews before a change.
    :param after: Output of evaluate_reviews after the change, with the same review.
    :return: Paired count changes and omitted unpaired/unresolved song counts.
    """
    if any(
        before[field] != after[field]
        for field in ("comparison_frame", "comparison_reviews", "label_type")
    ):
        raise ValueError("paired comparison requires identical frame and reviews")
    old = before["per_song"]
    new = after["per_song"]
    paired = sorted(set(old) & set(new))
    fields = ("true_positive", "false_positive", "false_negative")
    return {
        "paired_songs": len(paired),
        "before_only_resolved": len(set(old) - set(new)),
        "after_only_resolved": len(set(new) - set(old)),
        "net_changes": {
            field: sum(new[k][field] - old[k][field] for k in paired)
            for field in fields
        },
        "songs_with_increased_false_positive_count": sum(
            new[k]["false_positive"] > old[k]["false_positive"] for k in paired
        ),
        "songs_with_increased_false_negative_count": sum(
            new[k]["false_negative"] > old[k]["false_negative"] for k in paired
        ),
    }


def _uniform_interval(
    values: list[int], population: int, low: int, high: int
) -> list[float] | None:
    """Return a conservative 95% finite-population bound for a bounded mean."""
    n = len(values)
    if not n:
        return None
    mean = sum(values) / n
    if n == population:
        return [mean, mean]
    radius = (high - low) * sqrt((1 - (n - 1) / population) * log(40) / (2 * n))
    return [max(low, mean - radius), min(high, mean + radius)]


def evaluate_uniform_sample(
    records: list[Record],
    reviews: dict[SongKey, SongReview],
    kind: LabelType,
    seed: int,
    draws: int = 100,
) -> dict:
    """Evaluate exact song-union label agreement in a uniform synthetic sample.

    :param records: Full unexpanded fabricated frame, including unreviewed songs.
    :param reviews: Independent reviews only for drawn songs.
    :param kind: Genre or style.
    :param seed: Sampling seed.
    :param draws: Maximum number of uniformly sampled songs.
    :return: Sample details, descriptive review metrics and conservative interval.
    """
    sample = sample_songs(records, seed, draws)
    selected = set(sample["uniform_draws"])
    if set(reviews) - selected:
        raise ValueError("review contains a song outside the uniform sample")
    songs, _ = _group(records)
    evaluation = evaluate_reviews(
        [record for key in sample["uniform_draws"] for record in songs[key]],
        reviews,
        kind,
    )
    values = [
        int(result["false_positive"] == 0 and result["false_negative"] == 0)
        for result in evaluation["per_song"].values()
    ]
    accuracy = _ratio(sum(values), len(values))
    accuracy["interval_95"] = (
        _uniform_interval(values, len(songs), 0, 1)
        if len(values) == len(selected)
        else None
    )
    return {
        "seed": seed,
        "draws_requested": draws,
        "sampled_songs": len(selected),
        "sample_keys": sample["uniform_draws"],
        "population_songs": len(songs),
        "population_frame": evaluate_reviews(records, {}, kind)["comparison_frame"],
        "evaluation": evaluation,
        "exact_label_set_accuracy": accuracy,
    }


def compare_uniform_samples(before: dict, after: dict) -> dict:
    """Compare paired synthetic samples, retaining clustering by song.

    :param before: Output of evaluate_uniform_sample before a change.
    :param after: Output after a change with identical frame, seed and reviews.
    :return: Descriptive paired errors and bounded exact-agreement change.
    """
    if any(
        before[field] != after[field]
        for field in ("seed", "draws_requested", "sample_keys", "population_frame")
    ):
        raise ValueError("paired comparison requires the same uniform sample and frame")
    result = compare_paired(before["evaluation"], after["evaluation"])
    old = before["evaluation"]["per_song"]
    new = after["evaluation"]["per_song"]
    keys = sorted(set(old) & set(new))
    changes = [
        int(new[key]["false_positive"] == 0 and new[key]["false_negative"] == 0)
        - int(old[key]["false_positive"] == 0 and old[key]["false_negative"] == 0)
        for key in keys
    ]
    result["exact_label_set_accuracy_change"] = {
        "value": sum(changes) / len(changes) if changes else None,
        "interval_95": (
            _uniform_interval(changes, before["population_songs"], -1, 1)
            if len(keys) == before["sampled_songs"]
            else None
        ),
    }
    return result
