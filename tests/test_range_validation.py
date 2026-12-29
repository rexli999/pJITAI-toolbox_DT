"""Checks for validate_standardized_range: the min/max allowed values of the proximal outcome
and of continuous covariates. It returns (errors, warnings), each {"min": [...], "max": [...]}:
the messages shown under the minimum and under the maximum. Errors block saving; warnings
don't. includes/range_check.html repeats these rules for the browser.
"""
import pytest

from apps.home.helper import validate_standardized_range

NONE = {"min": [], "max": []}


@pytest.mark.parametrize("lo, hi", [(-3, 3), ("-3", "3"), (-2.3, 1.7), (-5, 5), (-1, 1)])
def test_typical_ranges_pass_cleanly(lo, hi):
    # (-2.3, 1.7) is the HeartSteps example on the proximal outcome page.
    assert validate_standardized_range(lo, hi) == (NONE, NONE)


@pytest.mark.parametrize("lo, hi, side, words", [
    (2, 2, "max", "greater than the minimum"),
    (3, -3, "max", "greater than the minimum"),
    (1, 4, "min", "0 or below"),
    (-4, -1, "max", "0 or above"),
    ("abc", 3, "min", "number"),
    ("nan", 3, "min", "number"),
    (-3, None, "max", "number"),
    (-3, "inf", "max", "number"),
])
def test_unusable_ranges_are_blocked_under_the_right_bound(lo, hi, side, words):
    errors, warnings = validate_standardized_range(lo, hi)
    other = "max" if side == "min" else "min"
    assert len(errors[side]) == 1 and words in errors[side][0]
    assert errors[other] == []
    assert warnings == NONE


def test_both_bounds_missing_gives_an_error_under_each():
    errors, _ = validate_standardized_range("", "")
    assert errors == {"min": ["Enter a number."], "max": ["Enter a number."]}


@pytest.mark.parametrize("lo, hi, side, words", [
    (-0.5, 3, "min", "minimum above -1"),
    (0, 3, "min", "minimum above -1"),
    (-3, 0.8, "max", "maximum below 1"),
    (-10, 3, "min", "minimum this far below 0"),
    (-2, 5.5, "max", "maximum this far above 0"),
])
def test_each_warning_goes_under_its_own_bound(lo, hi, side, words):
    errors, warnings = validate_standardized_range(lo, hi)
    other = "max" if side == "min" else "min"
    assert errors == NONE
    assert len(warnings[side]) == 1 and words in warnings[side][0]
    assert warnings[other] == []


def test_narrow_on_both_sides_warns_under_each():
    errors, warnings = validate_standardized_range(-0.5, 0.5)
    assert errors == NONE
    assert len(warnings["min"]) == 1 and len(warnings["max"]) == 1


def test_narrow_min_and_wide_max_warn_separately():
    errors, warnings = validate_standardized_range(-0.5, 8)
    assert errors == NONE
    assert "above -1" in warnings["min"][0] and "far above 0" in warnings["max"][0]
