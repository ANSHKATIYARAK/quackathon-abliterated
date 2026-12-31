"""Tests for receipts.sources.numbers."""

import math

import pytest

from receipts.sources.numbers import same_number


class TestSameNumberMatches:
    @pytest.mark.parametrize(
        ("claimed", "actual"),
        [
            ("71.34", 71.342),
            ("71.34", 71.335),
            ("71.34", 71.345),
            ("1,200", 1200),
            ("1,200", 1200.4),
            ("1,200", 1199.6),
            ("$3.5 trillion", 3.5e12),
            ("$3.5 trillion", 3.54e12),
            ("$3.5 trillion", 3.46e12),
            ("3.5T", 3.52e12),
            ("2 million", 2_000_000),
            ("2 million", 2_400_000),
            ("2 million", 1_600_000),
            ("1.5B", 1_540_000_000),
            ("500k", 500_400),
            ("about 5%", 5.0),
            ("about 5%", 5.3),
            ("around 5 percent", 4.7),
            ("~93.55", 93.552),
            ("approximately 1,200", 1200.2),
            ("₹71.34", 71.342),
            ("€100", 100.4),
            ("-3.42", -3.424),
            ("-$1.2 billion", -1.23e9),
            ("0", 0.0),
        ],
    )
    def test_precision_matches(self, claimed: str, actual: float) -> None:
        assert same_number(claimed, actual) is True


class TestSameNumberNearMisses:
    @pytest.mark.parametrize(
        ("claimed", "actual"),
        [
            ("71.34", 71.35),
            ("71.34", 71.346),
            ("71.34", 71.334),
            ("71.340", 71.342),
            ("1,200", 1201),
            ("1,200", 1199),
            ("$3.5 trillion", 3.56e12),
            ("$3.5 trillion", 3.44e12),
            ("$3.5 trillion", 3.5e9),
            ("2 million", 2_600_000),
            ("2 million", 1_400_000),
            ("about 5%", 5.6),
            ("about 5%", 4.4),
            ("-3.42", 3.42),
            ("0", 0.6),
        ],
    )
    def test_near_misses_do_not_match(self, claimed: str, actual: float) -> None:
        assert same_number(claimed, actual) is False


class TestSameNumberLive:
    def test_live_accepts_within_two_percent(self) -> None:
        assert same_number("335", 339.98, live=True) is True
        assert same_number("$346", 339.98, live=True) is True
        assert same_number("98", 100.0, live=True) is True
        assert same_number("102", 100.0, live=True) is True

    def test_live_rejects_beyond_two_percent(self) -> None:
        assert same_number("330", 339.98, live=True) is False
        assert same_number("97.9", 100.0, live=True) is False
        assert same_number("102.1", 100.0, live=True) is False

    def test_non_live_rejects_two_percent_drift(self) -> None:
        assert same_number("335", 339.98, live=False) is False


class TestSameNumberInvalid:
    @pytest.mark.parametrize(
        "bad",
        [
            "",
            "   ",
            "N/A",
            "five",
            "about 5 apples",
            "71.34.5",
            "1,2,3",
            "--5",
            "inf",
            "nan",
            "$",
        ],
    )
    def test_unparseable_raises_value_error(self, bad: str) -> None:
        with pytest.raises(ValueError):
            same_number(bad, 10.0)

    def test_non_finite_actual_returns_false(self) -> None:
        assert same_number("10", math.nan) is False
        assert same_number("10", math.inf) is False
        assert same_number("10", -math.inf) is False
