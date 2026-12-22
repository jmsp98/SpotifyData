"""Fabricated, in-memory orchestration; never connected to the application."""

from dataclasses import dataclass
from typing import Literal

from prototypes.release_classification import ReleaseCandidate
from src.pipeline.identity_corrections import Decision, Inspection
from src.pipeline.identity_evidence import Identifier, RecordingCandidate
from src.pipeline.identity_review import IdentityReview, IdentityReviewer, Observation


@dataclass(frozen=True)
class ReleaseObservation:
    """Caller-asserted release observations and an optional opaque key."""

    key: Identifier | None
    release: ReleaseCandidate


@dataclass(frozen=True)
class SyntheticRecord:
    """One fabricated included music record and its supplied release candidates."""

    query: Observation[RecordingCandidate]
    candidates: tuple[ReleaseObservation, ...]
    duration_ms: int
    search_scope: str


@dataclass(frozen=True)
class HistoricalDecision:
    """A historical direct recording decision, supplied solely for inspection."""

    query: Identifier
    candidate: Identifier
    decision: Decision


class _MemoryDecisions:
    """Minimal inspection adapter for IdentityReviewer, without persistence."""

    def __init__(self, history: tuple[HistoricalDecision, ...]) -> None:
        self._decisions: dict[frozenset[Identifier], Decision] = {}
        for item in history:
            if not isinstance(item, HistoricalDecision):
                raise TypeError("history must contain HistoricalDecision objects")
            if not isinstance(item.query, Identifier) or not isinstance(
                item.candidate, Identifier
            ):
                raise TypeError("historical keys must be Identifiers")
            if item.query == item.candidate or item.decision not in (
                "confirmed",
                "rejected",
            ):
                raise ValueError("invalid historical decision")
            pair = frozenset(
                Identifier(f"identity-review:recording:{key.namespace}", key.value)
                for key in (item.query, item.candidate)
            )
            if pair in self._decisions:
                raise ValueError("duplicate historical decision")
            self._decisions[pair] = item.decision

    def inspect(
        self, query: Identifier, candidates: tuple[Identifier, ...]
    ) -> Inspection:
        return Inspection(
            tuple(
                (candidate, self._decisions.get(frozenset((query, candidate))))
                for candidate in candidates
            ),
            False,
        )


@dataclass(frozen=True)
class RecordResult:
    """Unvalidated caller assertions and identity evidence, not a classification."""

    caller_asserted_record: SyntheticRecord
    review: IdentityReview
    genre_state: Literal["unresolved"] = "unresolved"
    style_state: Literal["unresolved"] = "unresolved"
    artist_estimate_state: Literal["unresolved"] = "unresolved"


@dataclass(frozen=True)
class Measures:
    """Record count, qualifying plays and listening milliseconds."""

    records: int
    plays: int
    milliseconds: int


@dataclass(frozen=True)
class LabelMeasures:
    """Included denominator and unresolved counts; no labels are transferred."""

    total: Measures
    provisional: Measures
    unresolved: Measures
    labels: dict[str, Measures]


@dataclass(frozen=True)
class FlowResult:
    """Fabricated record evidence and aggregate unresolved measures."""

    records: tuple[RecordResult, ...]
    genre: LabelMeasures
    style: LabelMeasures


def _measures(records: list[RecordResult]) -> Measures:
    return Measures(
        len(records),
        sum(record.caller_asserted_record.duration_ms >= 30_000 for record in records),
        sum(record.caller_asserted_record.duration_ms for record in records),
    )


def run(
    records: tuple[SyntheticRecord, ...],
    *,
    history: tuple[HistoricalDecision, ...] = (),
) -> FlowResult:
    """Review fabricated candidates and abstain from classification.

    :param records: Included synthetic music records, each with a finite candidate set.
    :param history: Optional historical direct decisions, never current assessments.
    :return: Per-record evidence and unresolved record, play and time denominators.
    """
    if not isinstance(records, tuple) or not all(
        isinstance(record, SyntheticRecord) for record in records
    ):
        raise TypeError("records must be a tuple of SyntheticRecord")
    if not isinstance(history, tuple):
        raise TypeError("history must be a tuple")
    reviewer = IdentityReviewer(_MemoryDecisions(history))
    results = []
    for record in records:
        if (
            type(record.duration_ms) is not int
            or not 0 <= record.duration_ms <= 3_600_000
        ):
            raise ValueError("duration must be included milliseconds from 0 to 3600000")
        if not isinstance(record.candidates, tuple) or not all(
            isinstance(candidate, ReleaseObservation) for candidate in record.candidates
        ):
            raise TypeError("candidates must be a tuple of ReleaseObservation")
        if not all(
            isinstance(candidate.release, ReleaseCandidate)
            for candidate in record.candidates
        ):
            raise TypeError("release must be a ReleaseCandidate")
        review = reviewer.inspect(
            "recording",
            record.query,
            tuple(
                Observation(item.key, item.release.recording)
                for item in record.candidates
            ),
            search_scope=record.search_scope,
        )
        results.append(RecordResult(record, review))
    output = tuple(results)
    total = _measures(results)
    measures = LabelMeasures(total, Measures(0, 0, 0), total, {})
    return FlowResult(
        output, measures, LabelMeasures(total, Measures(0, 0, 0), total, {})
    )
