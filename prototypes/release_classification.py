"""Synthetic, in-memory release evidence experiment, not a production classifier.

Caller assessments are assertions, not verified facts. No threshold, identity
inference, catalogue search, persistence, or correction management is performed.
"""

from dataclasses import dataclass
from typing import Literal

from src.pipeline.identity_evidence import (
    CandidateEvidence,
    RecordingCandidate,
    compare_recordings,
)

Assessment = Literal["confirmed", "rejected", "unresolved"]
Compilation = Literal["compilation", "non_compilation", "unknown"]
Support = Literal["supported", "unsupported", "unresolved"]
Disposition = Literal["provisional", "alternative", "unresolved", "unsupported"]


@dataclass(frozen=True)
class Label:
    """One caller-reviewed release label, not a verified track-level fact."""

    kind: Literal["genre", "style"]
    value: str
    support: Support
    rationale: str

    def __post_init__(self) -> None:
        if self.kind not in ("genre", "style"):
            raise ValueError("invalid label kind")
        if not isinstance(self.value, str) or not self.value.strip():
            raise ValueError("label value must be non-blank")
        if self.support not in ("supported", "unsupported", "unresolved"):
            raise ValueError("invalid label support")
        if not isinstance(self.rationale, str) or not self.rationale.strip():
            raise ValueError("label assessment requires a rationale")


@dataclass(frozen=True)
class ReleaseCandidate:
    """Supplied release, recording and independent caller assessments."""

    recording: RecordingCandidate
    release_source: str
    compilation: Compilation
    identity: Assessment
    identity_reference: str
    version: Assessment
    version_reference: str
    labels: tuple[Label, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.recording, RecordingCandidate):
            raise TypeError("recording must be a RecordingCandidate")
        if not isinstance(self.release_source, str) or not self.release_source.strip():
            raise ValueError("release source must be non-blank")
        if self.compilation not in ("compilation", "non_compilation", "unknown"):
            raise ValueError("invalid compilation state")
        if self.identity not in ("confirmed", "rejected", "unresolved"):
            raise ValueError("invalid identity assessment")
        if self.version not in ("confirmed", "rejected", "unresolved"):
            raise ValueError("invalid version assessment")
        for value in (self.identity_reference, self.version_reference):
            if not isinstance(value, str) or not value.strip():
                raise ValueError("assessments require an evidence reference")
        if not isinstance(self.labels, tuple) or not all(
            isinstance(label, Label) for label in self.labels
        ):
            raise TypeError("labels must be a tuple of Label")


@dataclass(frozen=True)
class CandidateResult:
    """A supplied candidate and the unchanged unresolved identity observations."""

    candidate: ReleaseCandidate
    identity: CandidateEvidence
    eligible: bool


@dataclass(frozen=True)
class LabelResult:
    """A label observation, its candidate index and provisional disposition."""

    candidate_index: int
    label: Label
    disposition: Disposition


@dataclass(frozen=True)
class Classification:
    """Provisional experiment output; its labels are not approved for statistics."""

    search_scope: str
    candidates: tuple[CandidateResult, ...]
    labels: tuple[LabelResult, ...]
    genres: frozenset[str]
    styles: frozenset[str]


def classify(
    query: RecordingCandidate,
    candidates: tuple[ReleaseCandidate, ...],
    *,
    search_scope: str,
) -> Classification:
    """Combine explicit synthetic assessments and retain all source observations.

    :param query: Fabricated listening recording description.
    :param candidates: Caller-supplied fabricated release candidates and reviews.
    :param search_scope: Scope and limitations of supplied candidates.
    :return: Provisional labels and all evidence, never statistical decisions.
    """
    if not isinstance(candidates, tuple) or not all(
        isinstance(candidate, ReleaseCandidate) for candidate in candidates
    ):
        raise TypeError("candidates must be a tuple of ReleaseCandidate")
    report = compare_recordings(
        query,
        tuple(candidate.recording for candidate in candidates),
        search_scope=search_scope,
    )
    results = []
    for candidate, evidence in zip(candidates, report.candidates):
        conflict = any(
            (item.field in ("titles", "credits") and item.relation != "same")
            or (
                item.field == "versions"
                and (item.relation != "same" or len(item.shared) != 1)
            )
            or (
                item.field.startswith("identifier:")
                and (
                    item.relation in ("different", "overlap")
                    or len(set(item.left)) > 1
                    or len(set(item.right)) > 1
                )
            )
            for item in evidence.evidence
        )
        eligible = (
            candidate.identity == "confirmed"
            and candidate.version == "confirmed"
            and not conflict
        )
        results.append(CandidateResult(candidate, evidence, eligible))

    preferred_kinds = {
        label.kind
        for result in results
        if result.eligible and result.candidate.compilation == "non_compilation"
        for label in result.candidate.labels
        if label.support == "supported"
    }
    labels = []
    for index, result in enumerate(results):
        for label in result.candidate.labels:
            disposition: Disposition
            if label.support == "unsupported":
                disposition = "unsupported"
            elif (
                not result.eligible
                or label.support == "unresolved"
                or result.candidate.compilation == "unknown"
            ):
                disposition = "unresolved"
            elif (
                result.candidate.compilation == "compilation"
                and label.kind in preferred_kinds
            ):
                disposition = "alternative"
            else:
                disposition = "provisional"
            labels.append(LabelResult(index, label, disposition))
    return Classification(
        report.search_scope,
        tuple(results),
        tuple(labels),
        frozenset(
            item.label.value
            for item in labels
            if item.label.kind == "genre" and item.disposition == "provisional"
        ),
        frozenset(
            item.label.value
            for item in labels
            if item.label.kind == "style" and item.disposition == "provisional"
        ),
    )
