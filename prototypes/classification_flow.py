"""Fabricated, in-memory orchestration; never connected to the application."""

from collections import Counter
from dataclasses import dataclass
from typing import Literal

from prototypes.release_classification import Label, ReleaseCandidate, classify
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


@dataclass(frozen=True)
class CurrentIdentityApproval:
    """Caller assertion over an exact synthetic pair and current review snapshot.

    This is not a verified identity decision or a production authorisation.
    """

    query: Observation[RecordingCandidate]
    candidate: ReleaseObservation
    review: IdentityReview
    rationale: str

    def __post_init__(self) -> None:
        if not isinstance(self.query, Observation):
            raise TypeError("approval query must be an Observation")
        if not isinstance(self.candidate, ReleaseObservation):
            raise TypeError("approval candidate must be a ReleaseObservation")
        if not isinstance(self.review, IdentityReview):
            raise TypeError("approval review must be an IdentityReview")
        if not isinstance(self.rationale, str) or not self.rationale.strip():
            raise ValueError("approval requires a rationale")


@dataclass(frozen=True)
class ProvisionalLabel:
    """Synthetic label with its source observation and caller approval."""

    label: Label
    candidate: ReleaseObservation
    approval: CurrentIdentityApproval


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
    """Caller assertions, identity evidence and optional synthetic label."""

    caller_asserted_record: SyntheticRecord
    review: IdentityReview
    genre_state: Literal["unresolved", "provisional"] = "unresolved"
    style_state: Literal["unresolved", "provisional"] = "unresolved"
    artist_estimate_state: Literal["unresolved"] = "unresolved"
    provisional_label: ProvisionalLabel | None = None


@dataclass(frozen=True)
class Measures:
    """Record count, qualifying plays and listening milliseconds."""

    records: int
    plays: int
    milliseconds: int


@dataclass(frozen=True)
class LabelMeasures:
    """Synthetic included denominator, provisional and unresolved counts."""

    total: Measures
    provisional: Measures
    unresolved: Measures
    labels: dict[str, Measures]


@dataclass(frozen=True)
class FlowResult:
    """Fabricated record evidence and aggregate synthetic measures."""

    records: tuple[RecordResult, ...]
    genre: LabelMeasures
    style: LabelMeasures


def _measures(records: list[RecordResult]) -> Measures:
    return Measures(
        len(records),
        sum(record.caller_asserted_record.duration_ms >= 30_000 for record in records),
        sum(record.caller_asserted_record.duration_ms for record in records),
    )


def _label_measures(records: list[RecordResult], kind: str) -> LabelMeasures:
    provisional = [
        record
        for record in records
        if record.provisional_label is not None
        and record.provisional_label.label.kind == kind
    ]
    unresolved = [
        record
        for record in records
        if record.provisional_label is None
        or record.provisional_label.label.kind != kind
    ]
    labels = {record.provisional_label.label.value for record in provisional}
    return LabelMeasures(
        _measures(records),
        _measures(provisional),
        _measures(unresolved),
        {
            value: _measures(
                [
                    record
                    for record in provisional
                    if record.provisional_label.label.value == value
                ]
            )
            for value in labels
        },
    )


def _provisional_label(
    record: SyntheticRecord,
    review: IdentityReview,
    approvals: tuple[CurrentIdentityApproval, ...],
) -> ProvisionalLabel | None:
    if len(record.candidates) != 1 or review.ambiguous or review.missing_keys:
        return None
    candidate = record.candidates[0]
    reviewed = review.candidates[0]
    if not reviewed.decision_available or reviewed.historical_decision == "rejected":
        return None
    matching = [
        approval
        for approval in approvals
        if approval.query == record.query
        and approval.candidate == candidate
        and approval.review == review
    ]
    if len(matching) != 1:
        return None
    release = candidate.release
    # Textual agreement alone cannot distinguish namesakes, even with an approval.
    identifiers = set(record.query.description.identifiers)
    if not identifiers or identifiers != set(release.recording.identifiers):
        return None
    if release.compilation != "non_compilation" or len(release.labels) != 1:
        return None
    classification = classify(
        record.query.description, (release,), search_scope=record.search_scope
    )
    if (
        len(classification.labels) != 1
        or classification.labels[0].disposition != "provisional"
    ):
        return None
    return ProvisionalLabel(release.labels[0], candidate, matching[0])


def run(
    records: tuple[SyntheticRecord, ...],
    *,
    history: tuple[HistoricalDecision, ...] = (),
    approvals: tuple[CurrentIdentityApproval, ...] = (),
) -> FlowResult:
    """Review fabricated candidates and optionally emit a synthetic label.

    :param records: Included synthetic records with unique occurrence observation keys.
    :param history: Optional historical direct decisions, never current assessments.
    :param approvals: Explicit caller assertions over exact current review snapshots.
    :return: Per-record evidence and synthetic record, play and time denominators.
    """
    if not isinstance(records, tuple) or not all(
        isinstance(record, SyntheticRecord) for record in records
    ):
        raise TypeError("records must be a tuple of SyntheticRecord")
    if not isinstance(history, tuple):
        raise TypeError("history must be a tuple")
    if not isinstance(approvals, tuple) or not all(
        isinstance(approval, CurrentIdentityApproval) for approval in approvals
    ):
        raise TypeError("approvals must be a tuple of CurrentIdentityApproval")
    reviewer = IdentityReviewer(_MemoryDecisions(history))
    occurrence_counts = Counter(
        record.query.key
        for record in records
        if isinstance(record.query, Observation)
        and isinstance(record.query.key, Identifier)
    )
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
        label = (
            _provisional_label(record, review, approvals)
            if occurrence_counts[record.query.key] == 1
            else None
        )
        results.append(
            RecordResult(
                record,
                review,
                (
                    "provisional"
                    if label and label.label.kind == "genre"
                    else "unresolved"
                ),
                (
                    "provisional"
                    if label and label.label.kind == "style"
                    else "unresolved"
                ),
                provisional_label=label,
            )
        )
    output = tuple(results)
    return FlowResult(
        output, _label_measures(results, "genre"), _label_measures(results, "style")
    )
