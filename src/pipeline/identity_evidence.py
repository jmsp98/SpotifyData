"""Partial, isolated identity-candidate retrieval and evidence; makes no links.

Inputs are supplied by the caller, including version and credit information. No
external catalogue is searched, no names are parsed into identities, and no
evidence is used to transfer classifications or alter listening attribution.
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

    Names, aliases and kind are supplied observations, not identity or group rules.
    The source is a caller-provided provenance reference, not a verified source.
    """

    source: str
    names: tuple[str, ...] = ()
    identifiers: tuple[Identifier, ...] = ()
    kind: str | None = None
    aliases: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.source, str):
            raise TypeError("ArtistCandidate.source must be str")
        _validate_tuple("ArtistCandidate.names", self.names, str)
        _validate_tuple("ArtistCandidate.aliases", self.aliases, str)
        _validate_tuple("ArtistCandidate.identifiers", self.identifiers, Identifier)
        if self.kind is not None and not isinstance(self.kind, str):
            raise TypeError("ArtistCandidate.kind must be str or None")


@dataclass(frozen=True)
class RecordingCandidate:
    """One sourced recording description, retaining release and credit context.

    Credits are display labels, not resolved artists. Versions are free-text
    observations such as live or remix, not a parsed or controlled vocabulary;
    an empty tuple means unknown, not studio. Title variants are supplied by the
    caller; no title or credit is parsed to produce them.
    """

    source: str
    titles: tuple[str, ...] = ()
    identifiers: tuple[Identifier, ...] = ()
    credits: tuple[str, ...] = ()
    albums: tuple[str, ...] = ()
    editions: tuple[str, ...] = ()
    versions: tuple[str, ...] = ()
    title_variants: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.source, str):
            raise TypeError("RecordingCandidate.source must be str")
        for field in (
            "titles",
            "credits",
            "albums",
            "editions",
            "versions",
            "title_variants",
        ):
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


@dataclass(frozen=True)
class RetrievalReport:
    """Evidence for retrieved candidates from a finite caller-supplied pool.

    Retrieval filters by normalised text or an exact namespaced identifier, not an
    exhaustive catalogue search or an identity decision. ``supplied_count``
    includes candidates not retrieved; no result does not mean that no corresponding
    entity exists. Like the
    foundation reports, this may contain private observations supplied by the
    caller and must not be logged or published as a matter of course.
    A query without non-blank text or an identifier yields ``no_query_keys``,
    even for an empty pool; ``supplied_count`` still reports the pool size.
    """

    search_scope: str
    candidates: tuple[CandidateEvidence, ...]
    supplied_count: int
    query: ArtistCandidate | RecordingCandidate

    @property
    def status(
        self,
    ) -> Literal[
        "candidates_unresolved",
        "no_retrieved_candidates",
        "no_supplied_candidates",
        "no_query_keys",
    ]:
        """Distinguish missing query keys from an empty or unmatched pool."""
        values = (
            self.query.names + self.query.aliases
            if isinstance(self.query, ArtistCandidate)
            else self.query.titles + self.query.title_variants
        )
        if not self.query.identifiers and not any(value.strip() for value in values):
            return "no_query_keys"
        if self.candidates:
            return "candidates_unresolved"
        return (
            "no_retrieved_candidates"
            if self.supplied_count
            else "no_supplied_candidates"
        )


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
                    _compare_values("aliases", query.aliases, candidate.aliases),
                    _compare_values(
                        "name_keys",
                        query.names + query.aliases,
                        candidate.names + candidate.aliases,
                    ),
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
                    for field in (
                        "titles",
                        "credits",
                        "albums",
                        "editions",
                        "versions",
                        "title_variants",
                    )
                )
                + (
                    _compare_values(
                        "title_keys",
                        query.titles + query.title_variants,
                        candidate.titles + candidate.title_variants,
                    ),
                ),
            )
            for candidate in candidates
        ),
    )


def _retrieval_match(
    left_values: tuple[str, ...],
    right_values: tuple[str, ...],
    left_ids: tuple[Identifier, ...],
    right_ids: tuple[Identifier, ...],
) -> bool:
    """Select a pair on a shared text value or exact namespaced identifier."""
    text = _compare_values("retrieval", left_values, right_values)
    return bool(text.shared or set(left_ids).intersection(right_ids))


def retrieve_artists(
    query: ArtistCandidate,
    candidates: tuple[ArtistCandidate, ...],
    *,
    search_scope: str,
) -> RetrievalReport:
    """Retrieve supplied artists by name, alias or identifier, never resolving them.

    Text keys use the foundation's whitespace, case and NFC normalisation;
    identifiers require an exact namespace and value. Variants not present in
    the supplied names, aliases or identifiers are not retrieved. Multiple matches are
    retained in input order without ranking or deduplication.

    :param query: Sourced artist description to investigate.
    :param candidates: Finite caller-supplied pool, in preferred output order.
    :param search_scope: Description of the pool and its known limitations.
    :return: Unresolved matches with comparison evidence and pool size.
    """
    if not isinstance(query, ArtistCandidate):
        raise TypeError("query must be ArtistCandidate")
    _validate_tuple("candidates", candidates, ArtistCandidate)
    matches = tuple(
        candidate
        for candidate in candidates
        if _retrieval_match(
            query.names + query.aliases,
            candidate.names + candidate.aliases,
            query.identifiers,
            candidate.identifiers,
        )
    )
    report = compare_artists(query, matches, search_scope=search_scope)
    return RetrievalReport(
        report.search_scope, report.candidates, len(candidates), query
    )


def retrieve_recordings(
    query: RecordingCandidate,
    candidates: tuple[RecordingCandidate, ...],
    *,
    search_scope: str,
) -> RetrievalReport:
    """Retrieve supplied recordings by title, supplied variant or identifier.

    Text keys use the foundation's whitespace, case and NFC normalisation;
    identifiers require an exact namespace and value. Title variants without
    a shared supplied key are missed. Credits and versions are evidence, not
    filters; no artist identity, version or attribution is inferred from them.
    Multiple matches are retained in input order without ranking or deduplication.

    :param query: Sourced recording description to investigate.
    :param candidates: Finite caller-supplied pool, in preferred output order.
    :param search_scope: Description of the pool and its known limitations.
    :return: Unresolved matches with comparison evidence and pool size.
    """
    if not isinstance(query, RecordingCandidate):
        raise TypeError("query must be RecordingCandidate")
    _validate_tuple("candidates", candidates, RecordingCandidate)
    matches = tuple(
        candidate
        for candidate in candidates
        if _retrieval_match(
            query.titles + query.title_variants,
            candidate.titles + candidate.title_variants,
            query.identifiers,
            candidate.identifiers,
        )
    )
    report = compare_recordings(query, matches, search_scope=search_scope)
    return RetrievalReport(
        report.search_scope, report.candidates, len(candidates), query
    )
