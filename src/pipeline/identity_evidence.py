"""Partial, isolated identity-candidate evidence; this module makes no links.

Inputs are supplied by the caller, including version and credit information. No
catalogue is searched, no names are parsed into identities, and no evidence is
used to transfer classifications or alter listening attribution.
"""

from dataclasses import dataclass
from typing import Literal
from unicodedata import normalize

Relation = Literal["same", "overlap", "different", "unknown"]


def _validate_tuple(field: str, value: object, element_type: type) -> None:
    """Reject incorrect containers and elements without exposing their values."""
    if not isinstance(value, tuple):
        raise TypeError(f"{field} must be a tuple of {element_type.__name__}")
    for index, element in enumerate(value):
        if not isinstance(element, element_type):
            raise TypeError(f"{field}[{index}] must be {element_type.__name__}")


@dataclass(frozen=True)
class Identifier:
    """An opaque string identifier in an exactly compared namespace.

    No encoding, Unicode, case or provider-specific canonicalisation is applied.
    """

    namespace: str
    value: str

    def __post_init__(self) -> None:
        if not isinstance(self.namespace, str):
            raise TypeError("Identifier.namespace must be str")
        if not isinstance(self.value, str):
            raise TypeError("Identifier.value must be str")
        if not self.namespace.strip() or not self.value.strip():
            raise ValueError("Identifier namespace and value must not be blank")


@dataclass(frozen=True)
class ArtistCandidate:
    """One sourced artist description, not a resolved artist identity.

    Names and kind are supplied observations, not universal alias or group rules.
    The source is a caller-provided provenance reference, not a verified source.
    """

    source: str
    names: tuple[str, ...] = ()
    identifiers: tuple[Identifier, ...] = ()
    kind: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.source, str):
            raise TypeError("ArtistCandidate.source must be str")
        _validate_tuple("ArtistCandidate.names", self.names, str)
        _validate_tuple("ArtistCandidate.identifiers", self.identifiers, Identifier)
        if self.kind is not None and not isinstance(self.kind, str):
            raise TypeError("ArtistCandidate.kind must be str or None")


@dataclass(frozen=True)
class RecordingCandidate:
    """One sourced recording description, retaining release and credit context.

    Credits are display labels, not resolved artists. Versions are free-text
    observations such as live or remix, not a parsed or controlled vocabulary;
    an empty tuple means unknown, not studio.
    """

    source: str
    titles: tuple[str, ...] = ()
    identifiers: tuple[Identifier, ...] = ()
    credits: tuple[str, ...] = ()
    albums: tuple[str, ...] = ()
    editions: tuple[str, ...] = ()
    versions: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.source, str):
            raise TypeError("RecordingCandidate.source must be str")
        for field in ("titles", "credits", "albums", "editions", "versions"):
            _validate_tuple(f"RecordingCandidate.{field}", getattr(self, field), str)
        _validate_tuple("RecordingCandidate.identifiers", self.identifiers, Identifier)


@dataclass(frozen=True)
class Evidence:
    """Raw observations and normalised sets, not identity or conflict verdicts.

    Shared and side-only values are reported only when both sides are present.
    They identify differences in supplied values, not incompatible identities.
    """

    field: str
    relation: Relation
    left: tuple[str, ...]
    right: tuple[str, ...]
    shared: tuple[str, ...] = ()
    left_only: tuple[str, ...] = ()
    right_only: tuple[str, ...] = ()


@dataclass(frozen=True)
class CandidateEvidence:
    """Evidence for a supplied candidate; it is always unresolved."""

    query: ArtistCandidate | RecordingCandidate
    candidate: ArtistCandidate | RecordingCandidate
    evidence: tuple[Evidence, ...]

    @property
    def status(self) -> Literal["unresolved"]:
        """Return unresolved without accepting a caller-supplied verdict."""
        return "unresolved"


@dataclass(frozen=True)
class CandidateReport:
    """Results only for the supplied candidates and caller-described scope."""

    search_scope: str
    candidates: tuple[CandidateEvidence, ...]

    def __post_init__(self) -> None:
        if not isinstance(self.search_scope, str) or not self.search_scope.strip():
            raise ValueError("Search scope must be a non-empty description")

    @property
    def status(self) -> Literal["candidates_unresolved", "no_supplied_candidates"]:
        """Return the operational state, without claiming source completeness."""
        return "candidates_unresolved" if self.candidates else "no_supplied_candidates"


def _compare_values(
    field: str, left: tuple[str, ...], right: tuple[str, ...], *, names: bool = True
) -> Evidence:
    """Compare present values while preserving raw observations in the result."""
    if names:
        clean_left = {
            normalize("NFC", normalize("NFC", " ".join(value.split())).casefold())
            for value in left
            if value.strip()
        }
        clean_right = {
            normalize("NFC", normalize("NFC", " ".join(value.split())).casefold())
            for value in right
            if value.strip()
        }
    else:
        clean_left = set(left)
        clean_right = set(right)
    if not clean_left or not clean_right:
        return Evidence(field, "unknown", left, right)
    shared = clean_left & clean_right
    if clean_left == clean_right:
        relation: Relation = "same"
    elif shared:
        relation = "overlap"
    else:
        relation = "different"
    return Evidence(
        field,
        relation,
        left,
        right,
        tuple(sorted(shared)),
        tuple(sorted(clean_left - clean_right)),
        tuple(sorted(clean_right - clean_left)),
    )


def _compare_identifiers(
    left: tuple[Identifier, ...], right: tuple[Identifier, ...]
) -> tuple[Evidence, ...]:
    """Compare identifiers only within the exact same namespace."""
    namespaces = sorted(
        {item.namespace for item in left} | {item.namespace for item in right}
    )
    if not namespaces:
        return (Evidence("identifier", "unknown", (), ()),)
    return tuple(
        _compare_values(
            f"identifier:{namespace}",
            tuple(item.value for item in left if item.namespace == namespace),
            tuple(item.value for item in right if item.namespace == namespace),
            names=False,
        )
        for namespace in namespaces
    )


def compare_artists(
    query: ArtistCandidate,
    candidates: tuple[ArtistCandidate, ...],
    *,
    search_scope: str,
) -> CandidateReport:
    """Compare supplied artist candidates, retaining namesake and alias uncertainty.

    :param query: Sourced artist description to investigate.
    :param candidates: Candidate descriptions already obtained by the caller.
    :param search_scope: Non-blank caller-described scope and known limitations.
    :return: Unresolved candidates and field-level evidence, without identity links.
    """
    if not isinstance(query, ArtistCandidate):
        raise TypeError("query must be ArtistCandidate")
    _validate_tuple("candidates", candidates, ArtistCandidate)
    return CandidateReport(
        search_scope=search_scope,
        candidates=tuple(
            CandidateEvidence(
                query,
                candidate,
                _compare_identifiers(query.identifiers, candidate.identifiers)
                + (
                    _compare_values("names", query.names, candidate.names),
                    _compare_values(
                        "kind",
                        (query.kind,) if query.kind else (),
                        (candidate.kind,) if candidate.kind else (),
                    ),
                ),
            )
            for candidate in candidates
        ),
    )


def compare_recordings(
    query: RecordingCandidate,
    candidates: tuple[RecordingCandidate, ...],
    *,
    search_scope: str,
) -> CandidateReport:
    """Compare supplied recording candidates without asserting equivalence.

    :param query: Sourced recording description to investigate.
    :param candidates: Candidate descriptions already obtained by the caller.
    :param search_scope: Non-blank caller-described scope and known limitations.
    :return: Unresolved candidates with identifiers, context and conflicts retained.
    """
    if not isinstance(query, RecordingCandidate):
        raise TypeError("query must be RecordingCandidate")
    _validate_tuple("candidates", candidates, RecordingCandidate)
    return CandidateReport(
        search_scope=search_scope,
        candidates=tuple(
            CandidateEvidence(
                query,
                candidate,
                _compare_identifiers(query.identifiers, candidate.identifiers)
                + tuple(
                    _compare_values(
                        field, getattr(query, field), getattr(candidate, field)
                    )
                    for field in ("titles", "credits", "albums", "editions", "versions")
                ),
            )
            for candidate in candidates
        ),
    )
