"""Field rule operators, called by the names and values a rules file uses."""

import pytest

from outreach.rules import build_check

SERVICE_AREA = ["4000-4299", "2485-2486"]


@pytest.mark.parametrize(
    ("postcode", "passes"),
    [
        ("3999", False),
        ("4000", True),
        ("4299", True),
        ("4300", False),
        ("2484", False),
        ("2485", True),
        ("2486", True),
        ("2487", False),
    ],
)
def test_in_ranges_includes_both_ends_of_each_range(postcode: str, passes: bool) -> None:
    assert build_check("in ranges", SERVICE_AREA).passes(postcode) is passes


@pytest.mark.parametrize("postcode", ["", "QLD", "42l5"])
def test_in_ranges_fails_a_value_that_is_not_a_number(postcode: str) -> None:
    assert build_check("in ranges", SERVICE_AREA).passes(postcode) is False


TARGET_TYPES = ["car dealer", "accountant"]


@pytest.mark.parametrize(
    ("business_type", "passes"),
    [
        ("car dealer", True),
        ("Car Dealer ", True),
        ("accountant", True),
        ("car dealers", False),
        ("credit repair", False),
        ("", False),
    ],
)
def test_is_one_of_ignores_case_and_surrounding_space(business_type: str, passes: bool) -> None:
    assert build_check("is one of", TARGET_TYPES).passes(business_type) is passes


@pytest.mark.parametrize(
    ("business_type", "passes"),
    [("credit repair", False), (" Credit Repair", False), ("car dealer", True), ("", True)],
)
def test_is_not_one_of_is_the_opposite_of_is_one_of(business_type: str, passes: bool) -> None:
    assert build_check("is not one of", ["credit repair"]).passes(business_type) is passes


@pytest.mark.parametrize(
    ("source", "passes"),
    [("website", True), ("Website", True), ("bought list", False), ("", False)],
)
def test_equals_matches_one_value(source: str, passes: bool) -> None:
    assert build_check("equals", "website").passes(source) is passes


@pytest.mark.parametrize(
    ("email", "passes"),
    [("sales@gcprestige.example", True), ("x", True), ("", False), ("   ", False)],
)
def test_is_not_empty_fails_blank_values(email: str, passes: bool) -> None:
    assert build_check("is not empty", None).passes(email) is passes


def test_an_unknown_operator_is_refused_with_the_operators_there_are() -> None:
    with pytest.raises(ValueError, match=r"'is any of'.*is one of, is not one of, in ranges"):
        build_check("is any of", ["car dealer"])


@pytest.mark.parametrize(
    ("operator", "value", "problem"),
    [
        ("in ranges", ["4000 to 4299"], "not a range"),
        ("in ranges", ["4299-4000"], "runs backwards"),
        ("in ranges", "4000-4299", "list"),
        ("is one of", [], "list"),
        ("equals", ["website"], "single value"),
        ("is not empty", "x", "takes no value"),
    ],
)
def test_a_value_that_does_not_suit_its_operator_is_refused(
    operator: str, value: str | list[str], problem: str
) -> None:
    with pytest.raises(ValueError, match=problem):
        build_check(operator, value)
