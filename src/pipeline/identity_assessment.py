"""Synthetic, transient evidence assessment; never an identity decision.

This module cannot authenticate an operator or establish that a caller supplied
fresh, complete observations. Its output must not authorise any data transfer.
"""

from dataclasses import dataclass, field
from typing import Literal

from src.pipeline.identity_evidence import (
    ArtistCandidate,
    CandidateEvidence,
    Identifier,
    RecordingCandidate,
    compare_artists,
    compare_recordings,
)
from src.pipeline.identity_review import Kind, Observation


@dataclass(frozen=True, repr=False)
class IdentitySnapshot:
    """One caller-supplied in-memory review context, not proof of freshness.

    The value is the exact proposed field value, not a normalised comparison.
    All candidate observations must be included, not just a chosen candidate.
    The caller owns the truth, provenance and completeness of every input.
    """

    kind: Kind
    query: Observation
    candidates: tuple[Observation, ...]
    selected: Identifier
    field: str
    value: str
    search_scope: str
    __hash__ = None

    def __post_init__(self) -> None:
        if self.kind not in ("artist", "recording"):
            raise ValueError("kind must be artist or recording")
        if not isinstance(self.query, Observation):
            raise TypeError("query must be an Observation")
        if not isinstance(self.candidates, tuple) or not all(
            isinstance(item, Observation) for item in self.candidates
        ):
            raise TypeError("candidates must be a tuple of Observation")
        if not isinstance(self.selected, Identifier):
            raise TypeError("selected must be an Identifier")
        expected = ArtistCandidate if self.kind == "artist" else RecordingCandidate
        for item in (self.query, *self.candidates):
            if item.key is not None and not isinstance(item.key, Identifier):
                raise TypeError("observation key must be an Identifier or None")
            if not isinstance(item.description, expected):
                raise TypeError("observation description does not match kind")
        keys = [item.key for item in self.candidates if item.key is not None]
        if len(set(keys)) != len(keys):
            raise ValueError("candidate keys must be distinct")
        for name in ("field", "value", "search_scope"):
            value = getattr(self, name)
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{name} must be a non-empty string")


@dataclass(frozen=True, repr=False)
class IdentityAssessment:
    """Non-authorising comparison result. Evidence can contain private data."""

    status: Literal["stale", "blocked", "needs_review"]
    blockers: tuple[str, ...]
    evidence: CandidateEvidence | None = field(repr=False)
    __hash__ = None


def assess_identity(
    reviewed: IdentitySnapshot, current: IdentitySnapshot
) -> IdentityAssessment:
    """Compare exact supplied snapshots and assess current evidence conservatively.

    :param reviewed: Context previously presented for inspection, in memory.
    :param current: Complete current caller-supplied context, in memory.
    :return: Stale, blocked or still needing review; never a decision or approval.
    """
    if not isinstance(reviewed, IdentitySnapshot) or not isinstance(
        current, IdentitySnapshot
    ):
        raise TypeError("reviewed and current must be IdentitySnapshot instances")

    blockers = []
    if reviewed != current:
        blockers.append("snapshot_changed")
    if current.query.key is None:
        blockers.append("query_key_missing")
    if any(item.key is None for item in current.candidates):
        blockers.append("candidate_key_missing")
    if current.query.key is not None and any(
        item.key == current.query.key for item in current.candidates
    ):
        blockers.append("self_pair")
    if len(current.candidates) > 1:
        blockers.append("candidate_ambiguity")
    selected = next(
        (item for item in current.candidates if item.key == current.selected), None
    )
    if selected is None:
        blockers.append("selected_candidate_missing")
        evidence = None
    else:
        compare = compare_artists if current.kind == "artist" else compare_recordings
        evidence = compare(
            current.query.description,
            (selected.description,),
            search_scope=current.search_scope,
        ).candidates[0]
        for item in evidence.evidence:
            if item.field == "versions" and item.relation == "unknown":
                blockers.append("version_unknown")
            # Overlap with extra identifiers or versions is also a possible conflict.
            differs = item.relation == "different" or (
                item.relation == "overlap" and (item.left_only or item.right_only)
            )
            if not differs:
                continue
            if item.field.startswith("identifier:"):
                if "identifier_conflict" not in blockers:
                    blockers.append("identifier_conflict")
            elif item.field == "kind":
                blockers.append("artist_kind_conflict")
            elif item.field == "versions":
                blockers.append("version_conflict")
            elif item.field == "credits":
                blockers.append("credit_conflict")

    status = (
        "stale" if reviewed != current else "blocked" if blockers else "needs_review"
    )
    return IdentityAssessment(status, tuple(blockers), evidence)
