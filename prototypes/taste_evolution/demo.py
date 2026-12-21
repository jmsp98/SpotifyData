"""Compare synthetic, mutually exclusive listening counts without app dependencies."""

from dataclasses import dataclass
from typing import Mapping


@dataclass(frozen=True)
class ItemChange:
    name: str
    before: int
    after: int
    before_share: float | None
    after_share: float | None
    share_change: float | None


@dataclass(frozen=True)
class Comparison:
    before_total: int
    after_total: int
    distance: float | None
    items: tuple[ItemChange, ...]


def compare_counts(before: Mapping[str, int], after: Mapping[str, int]) -> Comparison:
    """Compare complete count distributions over a common set of item identities.

    :param before: Counts for mutually exclusive categories in the first period.
    :param after: Counts under the same rules in the second period.
    :return: Totals, shares, changes in share and total variation distance. A share
        is unavailable when its own total is zero; distance and changes require
        both totals to be non-zero. Missing keys mean zero observed counts.
    """
    for counts in (before, after):
        if any(type(count) is not int or count < 0 for count in counts.values()):
            raise ValueError("Counts must be non-negative integers")

    before_total = sum(before.values())
    after_total = sum(after.values())
    items = []
    for name in sorted(before.keys() | after.keys()):
        first = before.get(name, 0)
        second = after.get(name, 0)
        first_share = first / before_total if before_total else None
        second_share = second / after_total if after_total else None
        change = (
            second_share - first_share
            if first_share is not None and second_share is not None
            else None
        )
        items.append(ItemChange(name, first, second, first_share, second_share, change))

    distance = (
        sum(abs(item.share_change) for item in items if item.share_change is not None)
        / 2
        if before_total and after_total
        else None
    )
    return Comparison(before_total, after_total, distance, tuple(items))


def _show_comparison(
    title: str, before: Mapping[str, int], after: Mapping[str, int], caveat: str
) -> None:
    result = compare_counts(before, after)
    print(f"\n{title}")
    print(f"Observed counts: {result.before_total} -> {result.after_total}")
    if result.distance is None:
        print("Distribution distance: unavailable (a period has no counts)")
    else:
        print(f"Distribution distance: {result.distance:.3f}")
    for item in result.items:
        first = (
            "unavailable" if item.before_share is None else f"{item.before_share:.1%}"
        )
        second = (
            "unavailable" if item.after_share is None else f"{item.after_share:.1%}"
        )
        change = (
            "unavailable"
            if item.share_change is None
            else f"{item.share_change * 100:+.1f} percentage points"
        )
        print(
            f"  {item.name}: {item.before} -> {item.after}; {first} -> {second}; {change}"
        )
    print(f"Caveat: {caveat}")


def main() -> None:
    """Print fixed examples; no files, network or listener data are used."""
    _show_comparison(
        "Trajectory, first to second period (equal duration)",
        {"A": 40, "B": 60},
        {"A": 60, "B": 140},
        "A has more plays but a smaller share as the total rises.",
    )
    _show_comparison(
        "Trajectory, second to third period (equal duration)",
        {"A": 60, "B": 140},
        {"A": 30, "B": 70},
        "The same shares can accompany fewer plays.",
    )
    _show_comparison(
        "Sparse periods (equal duration)",
        {"A": 1},
        {"B": 1},
        "One play per period gives a maximal distance, not evidence of an era.",
    )
    _show_comparison(
        "Unequal periods (30 days, then 60 days)",
        {"A": 30, "B": 30},
        {"A": 60, "B": 60},
        "Raw counts double, but counts per day and shares stay the same.",
    )
    _show_comparison(
        "Potentially incomplete second period",
        {"A": 50, "B": 50},
        {"A": 10, "B": 40},
        "Missing records could change both counts and shares; coverage is unknown.",
    )
    _show_comparison(
        "No observed plays in the first period",
        {},
        {"A": 2},
        "No denominator means no first-period share or distribution distance.",
    )


if __name__ == "__main__":
    main()
