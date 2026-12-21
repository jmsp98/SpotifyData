"""Standalone inspection of supplied identity evidence and local decisions.

No identity is inferred, and nothing here changes attribution or classifications.
Candidate descriptions and evidence are held in memory, not persisted.
"""

from dataclasses import dataclass
from typing import Generic, Literal, TypeVar

from src.pipeline.identity_corrections import Decision, IdentityCorrections
from src.pipeline.identity_evidence import (
    ArtistCandidate,
    CandidateEvidence,
    Identifier,
    RecordingCandidate,
    compare_artists,
    compare_recordings,
)

Candidate = TypeVar("Candidate", ArtistCandidate, RecordingCandidate)
Kind = Literal["artist", "recording"]


@dataclass(frozen=True)
class Observation(Generic[Candidate]):
    """A supplied description and its optional stable, opaque observation key.

    A key identifies the described observation, not a name or presumed identity.
    The caller is responsible for stable, unique keys across refreshes.
    """

    key: Identifier | None
    description: Candidate


@dataclass(frozen=True)
class ReviewedCandidate:
    """Current evidence and a historical decision, not a current identity link."""

    key: Identifier | None
    evidence: CandidateEvidence
    historical_decision: Decision | None
    decision_available: bool

    @property
    def decision_status(
        self,
    ) -> Literal["unavailable", "undecided", "needs_reconfirmation"]:
        """Require renewed review because no decision evidence was retained."""
        if not self.decision_available:
            return "unavailable"
        if self.historical_decision is not None:
            return "needs_reconfirmation"
        return "undecided"


@dataclass(frozen=True)
class IdentityReview:
    """A finite supplied candidate set, not an exhaustive identity search."""

    search_scope: str
    query_key: Identifier | None
    candidates: tuple[ReviewedCandidate, ...]
    ambiguous: bool

    @property
    def status(
        self,
    ) -> Literal["no_candidates", "ambiguous", "candidates_for_review"]:
        """Describe this supplied set without asserting source completeness."""
        if not self.candidates:
            return "no_candidates"
        if self.ambiguous:
            return "ambiguous"
        return "candidates_for_review"

    @property
    def missing_keys(self) -> bool:
        """Indicate whether any supplied observation lacks a stable key."""
        return self.query_key is None or any(
            item.key is None for item in self.candidates
        )


def _scoped(kind: Kind, key: Identifier) -> Identifier:
    if kind not in ("artist", "recording"):
        raise ValueError("kind must be artist or recording")
    if not isinstance(key, Identifier):
        raise TypeError("key must be an Identifier")
    return Identifier(f"identity-review:{kind}:{key.namespace}", key.value)


class IdentityReviewer:
    """Compare supplied candidates and inspect explicit local pair decisions.

    :param corrections: A caller-located, private decision store. Use a store
        dedicated to this API so its scoped keys are not written by other callers.
    """

    def __init__(self, corrections: IdentityCorrections) -> None:
        self._corrections = corrections

    def inspect(
        self,
        kind: Kind,
        query: Observation,
        candidates: tuple[Observation, ...],
        *,
        search_scope: str,
    ) -> IdentityReview:
        """Compare supplied candidates and expose historical direct decisions.

        Missing or self-paired keys cannot have a decision. No prior decision has
        verifiable evidence, so all candidates count towards ambiguity, including
        previously rejected ones. A sole candidate is not automatically confirmed.
        :param kind: Artist or recording domain; decision namespaces are isolated.
        :param query: Sourced query and optional stable observation key.
        :param candidates: Finite supplied observations, in display order.
        :param search_scope: Description of the supplied set and its limitations.
        :return: Evidence, historical decisions and conservative ambiguity.
        """
        if kind not in ("artist", "recording"):
            raise ValueError("kind must be artist or recording")
        if not isinstance(query, Observation):
            raise TypeError("query must be an Observation")
        if not isinstance(candidates, tuple) or not all(
            isinstance(candidate, Observation) for candidate in candidates
        ):
            raise TypeError("candidates must be a tuple of Observation")
        for observation in (query, *candidates):
            if observation.key is not None and not isinstance(
                observation.key, Identifier
            ):
                raise TypeError("observation key must be an Identifier or None")
        keys = [candidate.key for candidate in candidates if candidate.key is not None]
        if len(set(keys)) != len(keys):
            raise ValueError("candidate keys must be distinct")
        descriptions = tuple(candidate.description for candidate in candidates)
        if kind == "artist":
            report = compare_artists(
                query.description, descriptions, search_scope=search_scope
            )
        else:
            report = compare_recordings(
                query.description, descriptions, search_scope=search_scope
            )
        eligible = tuple(
            candidate.key
            for candidate in candidates
            if query.key is not None
            and candidate.key is not None
            and candidate.key != query.key
        )
        decisions = {}
        if query.key is not None and eligible:
            scoped_candidates = tuple(_scoped(kind, key) for key in eligible)
            inspection = self._corrections.inspect(
                _scoped(kind, query.key), scoped_candidates
            )
            decisions = dict(inspection.decisions)
            if len(inspection.decisions) != len(decisions) or set(decisions) != set(
                scoped_candidates
            ):
                raise ValueError(
                    "identity decision inspection returned mismatched keys"
                )
        reviewed = tuple(
            ReviewedCandidate(
                candidate.key,
                evidence,
                (
                    decisions.get(_scoped(kind, candidate.key))
                    if candidate.key is not None
                    else None
                ),
                candidate.key is not None and _scoped(kind, candidate.key) in decisions,
            )
            for candidate, evidence in zip(candidates, report.candidates)
        )
        return IdentityReview(
            report.search_scope,
            query.key,
            reviewed,
            len(reviewed) > 1,
        )

    def decide(
        self, kind: Kind, left: Identifier, right: Identifier, decision: Decision
    ) -> None:
        """Record an explicit same-entity decision, never an inferred credit.

        No evidence is retained, so even this decision will be reported as needing
        reconfirmation on inspection and cannot authorise identity transfer.

        :param kind: Artist or recording domain.
        :param left: Stable query observation key.
        :param right: Stable candidate observation key.
        :param decision: Explicitly confirmed or rejected equivalence.
        :return: None. Contradictions raise DecisionConflict.
        """
        self._corrections.decide(_scoped(kind, left), _scoped(kind, right), decision)

    def remove(self, kind: Kind, left: Identifier, right: Identifier) -> bool:
        """Remove a direct decision before reversing it.

        :param kind: Artist or recording domain.
        :param left: First stable observation key.
        :param right: Second stable observation key.
        :return: Whether a decision was removed.
        """
        return self._corrections.remove(_scoped(kind, left), _scoped(kind, right))
