"""Synthetic checks for the standalone distribution comparison."""

import pytest

from prototypes.taste_evolution.demo import compare_counts


def test_trajectory_separates_share_from_volume() -> None:
    first = compare_counts({"A": 40, "B": 60}, {"A": 60, "B": 140})
    second = compare_counts({"A": 60, "B": 140}, {"A": 30, "B": 70})

    assert (first.before_total, first.after_total) == (100, 200)
    assert (first.items[0].before, first.items[0].after) == (40, 60)
    assert first.items[0].share_change == pytest.approx(-0.1)
    assert first.distance == pytest.approx(0.1)
    assert second.items[0].share_change == pytest.approx(0)
    assert second.distance == pytest.approx(0)


def test_scaling_counts_independently_does_not_change_distance() -> None:
    baseline = compare_counts({"A": 4, "B": 6}, {"A": 3, "B": 7})
    scaled = compare_counts({"A": 8, "B": 12}, {"A": 30, "B": 70})
    assert scaled.distance == pytest.approx(baseline.distance)


def test_sparse_disjoint_distributions_and_missing_keys() -> None:
    result = compare_counts({"A": 1}, {"B": 1})
    assert result.distance == pytest.approx(1)
    assert [(item.name, item.before, item.after) for item in result.items] == [
        ("A", 1, 0),
        ("B", 0, 1),
    ]
    assert [item.share_change for item in result.items] == [-1, 1]


def test_positive_share_changes_sum_to_distribution_distance() -> None:
    result = compare_counts(
        {"A": 40, "B": 30, "C": 20, "D": 10},
        {"A": 10, "B": 20, "C": 30, "D": 40},
    )
    changes = [item.share_change for item in result.items]
    assert changes == pytest.approx([-0.3, -0.1, 0.1, 0.3])
    assert sum(change for change in changes if change is not None and change > 0) == (
        pytest.approx(result.distance)
    )
    assert result.distance == pytest.approx(0.4)


@pytest.mark.parametrize("before,after", [({}, {"A": 2}), ({"A": 2}, {}), ({}, {})])
def test_zero_total_makes_comparison_unavailable(
    before: dict[str, int], after: dict[str, int]
) -> None:
    result = compare_counts(before, after)
    assert result.distance is None
    assert all(item.share_change is None for item in result.items)
    if result.items:
        assert (result.items[0].before_share is None) == (not before)
        assert (result.items[0].after_share is None) == (not after)


@pytest.mark.parametrize("bad", [-1, 0.5, True])
@pytest.mark.parametrize("invalid_before", [True, False])
def test_rejects_invalid_counts(bad: int | float | bool, invalid_before: bool) -> None:
    before = {"A": bad if invalid_before else 1}
    after = {"A": 1 if invalid_before else bad}
    with pytest.raises(ValueError, match="non-negative integers"):
        compare_counts(before, after)


def test_unequal_duration_and_partial_history_need_external_context() -> None:
    unequal = compare_counts({"A": 30, "B": 30}, {"A": 60, "B": 60})
    partial = compare_counts({"A": 50, "B": 50}, {"A": 10, "B": 40})
    assert unequal.distance == pytest.approx(0)
    assert partial.distance == pytest.approx(0.3)
    # Counts alone cannot tell an incomplete period from a complete one.
    assert partial.items[0].share_change == pytest.approx(-0.3)


def test_relabelling_and_order_do_not_affect_distance_or_mutate_inputs() -> None:
    before = {"B": 2, "A": 8}
    after = {"C": 5, "A": 5}
    result = compare_counts(before, after)
    renamed = compare_counts({"Z": 8, "X": 2}, {"Y": 5, "Z": 5})
    assert result.distance == pytest.approx(0.5)
    assert renamed.distance == pytest.approx(result.distance)
    assert [item.name for item in result.items] == ["A", "B", "C"]
    assert before == {"B": 2, "A": 8}
    assert after == {"C": 5, "A": 5}
