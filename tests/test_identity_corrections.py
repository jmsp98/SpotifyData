"""Synthetic tests for the standalone local identity decision store."""

import os
import sqlite3
import stat

import pytest

from src.pipeline.identity_corrections import DecisionConflict, IdentityCorrections
from src.pipeline.identity_evidence import ArtistCandidate, Identifier, compare_artists


def test_decisions_survive_refresh_and_can_be_reversed(tmp_path):
    path = tmp_path / "decisions.sqlite"
    history = Identifier("local-artist", "stable-1")
    catalogue = Identifier("catalogue-artist", "42")
    store = IdentityCorrections(path)
    store.decide(history, catalogue, "confirmed")

    refreshed = IdentityCorrections(path)
    assert refreshed.get(catalogue, history) == "confirmed"
    with pytest.raises(DecisionConflict):
        refreshed.decide(history, catalogue, "rejected")
    refreshed.remove(catalogue, history)
    refreshed.decide(catalogue, history, "rejected")
    assert IdentityCorrections(path).get(history, catalogue) == "rejected"


def test_ambiguous_candidates_stay_unresolved_without_name_matching(tmp_path):
    store = IdentityCorrections(tmp_path / "decisions.sqlite")
    query = Identifier("local-artist", "1")
    first = Identifier("catalogue-artist", "1")
    namesake = Identifier("catalogue-artist", "2")
    result = store.inspect(query, (first, namesake))
    assert result.decisions == ((first, None), (namesake, None))
    assert result.ambiguous
    store.decide(query, namesake, "rejected")
    result = store.inspect(query, (first, namesake))
    assert result.decisions == ((first, None), (namesake, "rejected"))
    assert not result.ambiguous
    assert store.get(query, first) is None


def test_transitive_contradictions_are_blocked_without_inferred_decisions(tmp_path):
    store = IdentityCorrections(tmp_path / "decisions.sqlite")
    a = Identifier("local", "1")
    b = Identifier("catalogue", "1")
    c = Identifier("catalogue", "2")
    store.decide(a, b, "confirmed")
    store.decide(b, c, "rejected")
    with pytest.raises(DecisionConflict):
        store.decide(a, c, "confirmed")
    assert store.get(a, c) is None
    store.remove(b, c)
    store.decide(b, c, "confirmed")
    assert store.get(a, c) is None
    with pytest.raises(DecisionConflict):
        store.decide(a, c, "rejected")
    assert store.get(a, c) is None


def test_rejection_between_components_blocks_a_later_merge(tmp_path):
    store = IdentityCorrections(tmp_path / "decisions.sqlite")
    a, b = Identifier("local", "1"), Identifier("local", "2")
    c, d = Identifier("catalogue", "1"), Identifier("catalogue", "2")
    store.decide(a, b, "confirmed")
    store.decide(c, d, "confirmed")
    store.decide(b, d, "rejected")
    with pytest.raises(DecisionConflict):
        store.decide(a, c, "confirmed")
    assert store.get(a, c) is None
    assert store.get(b, d) == "rejected"


def test_identifiers_are_exact_namespaced_keys_and_inputs_are_checked(tmp_path):
    store = IdentityCorrections(tmp_path / "decisions.sqlite")
    left = Identifier("local", "1")
    right = Identifier("catalogue", "1")
    store.decide(left, right, "confirmed")
    assert store.get(left, Identifier("Catalogue", "1")) is None
    assert store.get(left, Identifier("catalogue", "01")) is None
    with pytest.raises(ValueError):
        store.decide(left, left, "confirmed")
    with pytest.raises(ValueError):
        store.decide(left, right, "maybe")
    with pytest.raises(ValueError):
        store.inspect(left, (right, right))
    assert not store.remove(left, Identifier("other", "1"))


def test_new_store_is_private_and_existing_unrelated_db_is_not_modified(tmp_path):
    path = tmp_path / "decisions.sqlite"
    IdentityCorrections(path)
    assert stat.S_IMODE(os.stat(path).st_mode) & 0o077 == 0
    other = tmp_path / "other.sqlite"
    with sqlite3.connect(other) as connection:
        connection.execute("CREATE TABLE unrelated (value TEXT)")
        connection.execute("INSERT INTO unrelated VALUES ('keep')")
    with pytest.raises(ValueError):
        IdentityCorrections(other)
    with sqlite3.connect(other) as connection:
        assert connection.execute("SELECT value FROM unrelated").fetchall() == [
            ("keep",)
        ]


def test_evidence_does_not_create_decisions_for_namesakes_or_groups(tmp_path):
    store = IdentityCorrections(tmp_path / "decisions.sqlite")
    person = Identifier("local-artist", "person")
    namesake = Identifier("catalogue-artist", "namesake")
    group = Identifier("catalogue-artist", "group")
    report = compare_artists(
        ArtistCandidate(
            source="fixture", names=("Echo",), kind="person", identifiers=(person,)
        ),
        (
            ArtistCandidate(
                source="fixture",
                names=("Echo",),
                kind="person",
                identifiers=(namesake,),
            ),
            ArtistCandidate(
                source="fixture", names=("Echo",), kind="group", identifiers=(group,)
            ),
        ),
        search_scope="synthetic candidates",
    )
    assert all(candidate.status == "unresolved" for candidate in report.candidates)
    assert store.inspect(person, (namesake, group)).ambiguous
    store.decide(person, namesake, "confirmed")
    assert store.get(person, group) is None
    assert store.inspect(person, (namesake, group)).ambiguous
