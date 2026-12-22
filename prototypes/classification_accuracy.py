"""Synthetic-only, in-memory accuracy evaluation with explicit reviewed truth.

Identifiers are opaque caller-supplied recording tokens, never inferred from names.
All outputs, including sampling manifests, are private and not disclosure-safe.
"""

from collections import Counter
from dataclasses import dataclass, field
from typing import Literal

from prototypes.classification_evaluation import (
    LabelType,
    Record,
    SongKey,
    _group,
    _ratio,
    sample_songs,
)


@dataclass(frozen=True)
class Prediction:
    """One song-level prediction; None means no recording identity asserted."""

    recording: str | None
    genres: frozenset[str]
    styles: frozenset[str]

    def __post_init__(self) -> None:
        if self.recording is not None and (
            not isinstance(self.recording, str) or not self.recording.strip()
        ):
            raise ValueError("recording token must be nonblank")
        if any(
            not isinstance(labels, frozenset) for labels in (self.genres, self.styles)
        ):
            raise ValueError("predicted labels must be frozensets")
        if any(
            not isinstance(label, str) or not label.strip()
            for labels in (self.genres, self.styles)
            for label in labels
        ):
            raise ValueError("label tokens must be nonblank strings")


@dataclass(frozen=True)
class ReviewedTruth:
    """Explicit independent user review; None means unresolved, never absence.

    Empty label sets are reviewed absences. Uncertainty requires a reason. The
    caller is responsible for preserving evidence and avoiding prediction leakage.
    """

    recording: str | None
    genres: frozenset[str] | None
    styles: frozenset[str] | None
    uncertainty: str | None
    user_reviewed: bool

    def __post_init__(self) -> None:
        if self.user_reviewed is not True:
            raise ValueError("truth requires explicit user review")
        if self.recording is None or self.genres is None or self.styles is None:
            if not isinstance(self.uncertainty, str) or not self.uncertainty.strip():
                raise ValueError("unresolved truth requires an uncertainty reason")
        if self.recording is not None and (
            not isinstance(self.recording, str) or not self.recording.strip()
        ):
            raise ValueError("recording token must be nonblank")
        if any(
            labels is not None and not isinstance(labels, frozenset)
            for labels in (self.genres, self.styles)
        ):
            raise ValueError("reviewed labels must be frozensets or unresolved")
        if any(
            not isinstance(label, str) or not label.strip()
            for labels in (self.genres, self.styles)
            if labels is not None
            for label in labels
        ):
            raise ValueError("label tokens must be nonblank strings")


@dataclass(frozen=True)
class AccuracyEvaluation:
    """Aggregate report and explicitly separate, private comparison context.

    Aggregate counts can still reveal information in small cells. Neither part is
    automatically safe to publish; the private context must never be published.
    """

    aggregate: dict
    private: dict = field(repr=False)


def evaluate_accuracy(
    records: list[Record],
    predictions: dict[SongKey, Prediction],
    reviews: dict[SongKey, ReviewedTruth],
    strata: dict[SongKey, str],
    kind: LabelType,
    *,
    sample: Literal["census", "uniform", "time"] = "census",
    seed: int = 37,
    draws: int = 100,
    declared_strata: frozenset[str] | None = None,
) -> AccuracyEvaluation:
    """Evaluate fixed song predictions against explicitly reviewed synthetic truth.

    Uniform draws are without replacement; time draws are with replacement and
    repetitions count once per draw, without weighting by listening time again.
    All rates are descriptive, including random samples; no interval or population
    inference is provided. Missing and unresolved reviews remain in selected
    totals but are excluded from resolved metric denominators.

    :param records: Full unexpanded fabricated frame.
    :param predictions: One explicit prediction for every eligible provisional song.
    :param reviews: User-reviewed references, possibly incomplete.
    :param strata: One fixed, predeclared diagnostic stratum per eligible song.
    :param kind: Genre or style, evaluated separately.
    :param sample: Census, uniform songs, or time-proportional song draws.
    :param seed: Private sampling seed, also retained for paired comparison.
    :param draws: Requested random sample size; ignored for census selection.
    :param declared_strata: Optional complete set, including empty strata.
    :return: Separate aggregate report and private pairing context.
    """
    if kind not in ("genre", "style") or sample not in ("census", "uniform", "time"):
        raise ValueError("invalid label type or sample design")
    songs, _ = _group(records)
    frame = set(songs)
    if set(predictions) != frame or set(strata) != frame or set(reviews) - frame:
        raise ValueError(
            "predictions and strata must cover the frame; reviews must be in it"
        )
    if any(
        not isinstance(value, str) or not value.strip() for value in strata.values()
    ):
        raise ValueError("each stratum must be a nonblank string")
    if declared_strata is None:
        declared_strata = frozenset(strata.values())
    if not isinstance(declared_strata, frozenset) or any(
        not isinstance(value, str) or not value.strip() for value in declared_strata
    ):
        raise ValueError("declared strata must be a frozenset of nonblank strings")
    if set(strata.values()) - declared_strata:
        raise ValueError("every assigned stratum must be declared")
    stratum_ids = {
        name: f"stratum_{index}"
        for index, name in enumerate(sorted(declared_strata), start=1)
    }
    design = sample_songs(records, seed, draws)
    selected = (
        sorted(songs)
        if sample == "census"
        else design["uniform_draws" if sample == "uniform" else "weighted_draws"]
    )
    multiplicity = Counter(selected)
    weights = {
        key: {
            "songs": 1,
            "plays": sum(record.duration_ms >= 30_000 for record in group),
            "milliseconds": sum(record.duration_ms for record in group),
        }
        for key, group in songs.items()
    }
    measures = ("draws",) if sample == "time" else ("songs", "plays", "milliseconds")
    sections = ["overall", *stratum_ids.values()]
    totals: dict[str, dict[str, Counter]] = {
        section: {measure: Counter() for measure in measures} for section in sections
    }
    population = {section: Counter() for section in sections}
    sample_totals = {section: Counter() for section in sections}
    for key in songs:
        for section in ("overall", stratum_ids[strata[key]]):
            population[section].update(weights[key])
            if key in multiplicity:
                sample_totals[section].update(weights[key])
                sample_totals[section]["occurrences"] += multiplicity[key]
    for key, repeats in multiplicity.items():
        prediction = predictions[key]
        review = reviews.get(key)
        for section in ("overall", stratum_ids[strata[key]]):
            bucket = totals[section]
            for measure in measures:
                weight = (
                    repeats if measure == "draws" else repeats * weights[key][measure]
                )
                count = bucket[measure]
                count["selected"] += weight
                if review is None:
                    count["unreviewed"] += weight
                    continue
                count["reviewed"] += weight
                if review.recording is None:
                    count["identity_unresolved"] += weight
                    count["labels_blocked_by_identity"] += weight
                    continue
                count["identity_resolved"] += weight
                if prediction.recording is not None:
                    count["identity_asserted"] += weight
                    if prediction.recording == review.recording:
                        count["identity_correct"] += weight
                truth = getattr(review, kind + "s")
                if truth is None:
                    count["labels_unresolved"] += weight
                    continue
                count["labels_resolved"] += weight
                predicted = getattr(prediction, kind + "s")
                count["label_exact"] += weight * (predicted == truth)
                count["label_true_positive"] += weight * len(predicted & truth)
                count["label_false_positive"] += weight * len(predicted - truth)
                count["label_false_negative"] += weight * len(truth - predicted)

    def summarise(count: Counter) -> dict:
        tp = count["label_true_positive"]
        return {
            "counts": {
                name: count[name]
                for name in (
                    "selected",
                    "unreviewed",
                    "reviewed",
                    "identity_unresolved",
                    "identity_resolved",
                    "identity_asserted",
                    "identity_correct",
                    "labels_blocked_by_identity",
                    "labels_unresolved",
                    "labels_resolved",
                    "label_exact",
                    "label_true_positive",
                    "label_false_positive",
                    "label_false_negative",
                )
            },
            "identity_precision": _ratio(
                count["identity_correct"], count["identity_asserted"]
            ),
            "identity_recall": _ratio(
                count["identity_correct"], count["identity_resolved"]
            ),
            "label_exact": _ratio(count["label_exact"], count["labels_resolved"]),
            "label_precision": _ratio(tp, tp + count["label_false_positive"]),
            "label_recall": _ratio(tp, tp + count["label_false_negative"]),
        }

    aggregate = {
        "interpretation": "Descriptive selected cases only; no population inference or confidence interval.",
        "sample": sample,
        "label_type": kind,
        "draws_requested": draws if sample != "census" else None,
        "selected_occurrences_unit": (
            "enumerated songs" if sample == "census" else "draws including repeats"
        ),
        "population_songs": len(songs),
        "selected_occurrences": len(selected),
        "selected_distinct_songs": len(multiplicity),
        "zero_time_songs": design["zero_time_songs"],
        "frame_and_sample_totals": {
            section: {
                "population": {
                    unit: population[section][unit]
                    for unit in ("songs", "plays", "milliseconds")
                },
                "selected_distinct_song_totals": {
                    unit: sample_totals[section][unit]
                    for unit in ("songs", "plays", "milliseconds")
                },
                "selected_occurrences": sample_totals[section]["occurrences"],
            }
            for section in sections
        },
        "results": {
            name: {unit: summarise(count) for unit, count in units.items()}
            for name, units in totals.items()
        },
    }
    private = {
        "stratum_names": {value: key for key, value in stratum_ids.items()},
        "pairing": {
            "seed": seed,
            "draws_requested": draws if sample != "census" else None,
            "frame": {key: (weights[key], stratum_ids[strata[key]]) for key in songs},
            "records": {
                key: sorted(
                    (
                        r.context is not None,
                        r.context.name if r.context else "",
                        r.duration_ms,
                        r.uri is not None,
                        r.uri or "",
                    )
                    for r in group
                )
                for key, group in songs.items()
            },
            "selected": selected,
            "reviews": dict(reviews),
            "kind": kind,
            "stratum_names": {value: key for key, value in stratum_ids.items()},
        },
        "outcomes": {
            key: (
                (
                    None
                    if key not in reviews or reviews[key].recording is None
                    else predictions[key].recording == reviews[key].recording
                ),
                (
                    None
                    if key not in reviews
                    or reviews[key].recording is None
                    or getattr(reviews[key], kind + "s") is None
                    else getattr(predictions[key], kind + "s")
                    == getattr(reviews[key], kind + "s")
                ),
            )
            for key in multiplicity
        },
    }
    return AccuracyEvaluation(aggregate=aggregate, private=private)


def compare_accuracy(before: AccuracyEvaluation, after: AccuracyEvaluation) -> dict:
    """Compare weighted counts on identical frozen frames, samples and reviews.

    :param before: Accuracy output for the original predictions.
    :param after: Accuracy output for new predictions on the same review frame.
    :return: Descriptive paired changes and their common resolved denominators.
    """
    if before.private["pairing"] != after.private["pairing"] or any(
        before.aggregate[key] != after.aggregate[key]
        for key in ("sample", "draws_requested")
    ):
        raise ValueError(
            "paired comparison requires identical frame, sample and reviews"
        )
    result = {}
    for section, units in before.aggregate["results"].items():
        result[section] = {}
        for unit, old in units.items():
            new = after.aggregate["results"][section][unit]
            counts = old["counts"]
            changes = Counter()
            for key, repeats in Counter(before.private["pairing"]["selected"]).items():
                weights, stratum = before.private["pairing"]["frame"][key]
                if section != "overall" and section != stratum:
                    continue
                weight = repeats if unit == "draws" else repeats * weights[unit]
                for index, name in enumerate(("identity", "label_exact")):
                    old_outcome = before.private["outcomes"][key][index]
                    new_outcome = after.private["outcomes"][key][index]
                    if old_outcome is False and new_outcome is True:
                        changes[name + "_improved"] += weight
                    if old_outcome is True and new_outcome is False:
                        changes[name + "_regressed"] += weight
            result[section][unit] = {
                "identity_correct_change": {
                    "numerator": new["counts"]["identity_correct"]
                    - counts["identity_correct"],
                    "denominator": counts["identity_resolved"],
                },
                "label_exact_change": {
                    "numerator": new["counts"]["label_exact"] - counts["label_exact"],
                    "denominator": counts["labels_resolved"],
                },
                "label_error_count_changes": {
                    name: new["counts"][name] - counts[name]
                    for name in ("label_false_positive", "label_false_negative")
                },
                "improved_and_regressed": {
                    name: changes[name]
                    for name in (
                        "identity_improved",
                        "identity_regressed",
                        "label_exact_improved",
                        "label_exact_regressed",
                    )
                },
            }
    return {
        "interpretation": before.aggregate["interpretation"],
        "sample": before.aggregate["sample"],
        "label_type": before.aggregate["label_type"],
        "draws_requested": before.aggregate["draws_requested"],
        "selected_occurrences_unit": before.aggregate["selected_occurrences_unit"],
        "paired_outcome_units": (
            "draws including repeats"
            if before.aggregate["sample"] == "time"
            else "songs, qualifying plays, or milliseconds as indicated"
        ),
        "frame_and_sample_totals": before.aggregate["frame_and_sample_totals"],
        "results": result,
    }
