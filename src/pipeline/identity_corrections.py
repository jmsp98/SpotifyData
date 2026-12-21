"""Explicit local artist identity decisions, independent of production attribution.

This foundation does not complete issue #58: it persists identifiers and decisions
only, not the evidence behind them. Identifiers are caller-supplied stable opaque
keys, not names or row positions; no candidate metadata is stored.
The caller must choose a private local path and manage deletion and consent.
"""

import os
import sqlite3
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from src.pipeline.identity_evidence import Identifier

Decision = Literal["confirmed", "rejected"]


class DecisionConflict(ValueError):
    """An explicit decision would contradict existing decisions."""


@dataclass(frozen=True)
class Inspection:
    """Direct decisions for supplied candidates, without inferred identity links."""

    decisions: tuple[tuple[Identifier, Decision | None], ...]
    ambiguous: bool


def _key(identifier: Identifier) -> tuple[str, str]:
    if not isinstance(identifier, Identifier):
        raise TypeError("identity keys must be Identifier instances")
    return identifier.namespace, identifier.value


def _pair(left: Identifier, right: Identifier) -> tuple[tuple[str, str], ...]:
    keys = sorted((_key(left), _key(right)))
    if keys[0] == keys[1]:
        raise ValueError("a decision requires two distinct identifiers")
    return tuple(keys)


def _get(
    connection: sqlite3.Connection, left: Identifier, right: Identifier
) -> Decision | None:
    a, b = _pair(left, right)
    row = connection.execute(
        "SELECT decision FROM decisions WHERE left_namespace = ? AND "
        "left_value = ? AND right_namespace = ? AND right_value = ?",
        (*a, *b),
    ).fetchone()
    if row is None:
        return None
    if row[0] not in ("confirmed", "rejected"):
        raise ValueError("invalid stored decision")
    return row[0]


class IdentityCorrections:
    """A private, caller-located SQLite store of pairwise artist decisions.

    :param path: File in an existing trusted private local directory. New files
        are created owner-readable and writable only. No default path is used.
    """

    def __init__(self, path: Path) -> None:
        self._path = Path(path)
        try:
            fd = os.open(self._path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        except FileExistsError:
            pass
        else:
            os.close(fd)
        with closing(self._connect()) as connection, connection:
            connection.execute("BEGIN IMMEDIATE")
            version = connection.execute("PRAGMA user_version").fetchone()[0]
            tables = connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            ).fetchall()
            if version == 0 and not tables:
                connection.execute(
                    "CREATE TABLE decisions ("
                    "left_namespace TEXT NOT NULL, left_value TEXT NOT NULL, "
                    "right_namespace TEXT NOT NULL, right_value TEXT NOT NULL, "
                    "decision TEXT NOT NULL CHECK(decision IN ('confirmed', 'rejected')), "
                    "PRIMARY KEY(left_namespace, left_value, right_namespace, right_value))"
                )
                connection.execute("PRAGMA user_version = 1")
            elif version != 1 or tables != [("decisions",)]:
                raise ValueError("unrecognised identity decision store")

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self._path)

    def get(self, left: Identifier, right: Identifier) -> Decision | None:
        """Return the direct decision, or None; never infer a transitive link.

        :param left: First stable namespaced identifier.
        :param right: Second stable namespaced identifier.
        :return: Explicit decision if one exists.
        """
        with closing(self._connect()) as connection:
            return _get(connection, left, right)

    def inspect(
        self, query: Identifier, candidates: tuple[Identifier, ...]
    ) -> Inspection:
        """Inspect explicit decisions for a caller-supplied candidate set.

        Ambiguity means more than one candidate has not been explicitly rejected;
        it does not assert that the list is exhaustive or any candidate is correct.
        :param query: Stable identifier to review.
        :param candidates: Distinct stable candidate identifiers.
        :return: Pairwise decisions in input order and conservative ambiguity flag.
        """
        _key(query)
        if not isinstance(candidates, tuple):
            raise TypeError("candidates must be a tuple")
        if len({_key(candidate) for candidate in candidates}) != len(candidates):
            raise ValueError("candidates must be distinct")
        with closing(self._connect()) as connection:
            connection.execute("BEGIN")
            decisions = tuple(
                (candidate, _get(connection, query, candidate))
                for candidate in candidates
            )
        return Inspection(
            decisions, sum(value != "rejected" for _, value in decisions) > 1
        )

    def decide(self, left: Identifier, right: Identifier, decision: Decision) -> None:
        """Record an explicit decision unless it contradicts existing decisions.

        Confirmed links are treated as equivalence only for contradiction checks,
        never as automatically returned or applied links. Remove a decision before
        changing it. Checking and writing occur in one SQLite transaction.
        :param left: First stable namespaced identifier.
        :param right: Second stable namespaced identifier.
        :param decision: Explicitly confirmed or rejected relationship.
        """
        a, b = _pair(left, right)
        if decision not in ("confirmed", "rejected"):
            raise ValueError("decision must be confirmed or rejected")
        with closing(self._connect()) as connection, connection:
            connection.execute("BEGIN IMMEDIATE")
            rows = connection.execute("SELECT * FROM decisions").fetchall()
            existing = None
            graph: dict[tuple[str, str], set[tuple[str, str]]] = {}
            rejections = []
            for ln, lv, rn, rv, state in rows:
                x, y = (ln, lv), (rn, rv)
                if (x, y) == (a, b):
                    existing = state
                if state == "confirmed":
                    graph.setdefault(x, set()).add(y)
                    graph.setdefault(y, set()).add(x)
                elif state == "rejected":
                    rejections.append((x, y))
                else:
                    raise ValueError("invalid stored decision")
            if existing is not None:
                if existing != decision:
                    raise DecisionConflict(
                        "remove the existing decision before changing it"
                    )
                return

            def component(start: tuple[str, str]) -> set[tuple[str, str]]:
                seen = {start}
                pending = [start]
                while pending:
                    for neighbour in graph.get(pending.pop(), ()):
                        if neighbour not in seen:
                            seen.add(neighbour)
                            pending.append(neighbour)
                return seen

            left_component = component(a)
            right_component = component(b)
            if decision == "rejected" and b in left_component:
                raise DecisionConflict("rejection conflicts with confirmed links")
            if decision == "confirmed" and any(
                (x in left_component and y in right_component)
                or (y in left_component and x in right_component)
                for x, y in rejections
            ):
                raise DecisionConflict("confirmation conflicts with a rejected link")
            connection.execute(
                "INSERT INTO decisions VALUES (?, ?, ?, ?, ?)", (*a, *b, decision)
            )

    def remove(self, left: Identifier, right: Identifier) -> bool:
        """Remove a direct decision, leaving all other decisions untouched.

        :param left: First stable namespaced identifier.
        :param right: Second stable namespaced identifier.
        :return: Whether a decision was removed.
        """
        a, b = _pair(left, right)
        with closing(self._connect()) as connection, connection:
            cursor = connection.execute(
                "DELETE FROM decisions WHERE left_namespace = ? AND left_value = ? "
                "AND right_namespace = ? AND right_value = ?",
                (*a, *b),
            )
            return cursor.rowcount > 0
