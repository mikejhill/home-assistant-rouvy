"""Tests for the Fields accessors."""

from __future__ import annotations

import math
from datetime import UTC, date, datetime

import pytest

from custom_components.rouvy.fields import Fields


class TestFields:
    """Typed, forgiving accessors."""

    @pytest.mark.parametrize(
        ("value", "expected"),
        [("x", "x"), ("", None), (3, None), (None, None)],
    )
    def test_text(self, value: object, expected: str | None) -> None:
        """text() returns only non-empty strings."""
        assert Fields({"k": value}).text("k") == expected

    @pytest.mark.parametrize(
        ("value", "expected"),
        [
            (3, 3.0),
            (2.5, 2.5),
            ("4.5", 4.5),
            ("abc", None),
            ("INF", None),
            ("-inf", None),
            ("NaN", None),
            (True, None),
            (math.nan, None),
            (math.inf, None),
            (None, None),
            ([1], None),
        ],
    )
    def test_number(self, value: object, expected: float | None) -> None:
        """number() accepts finite numbers and numeric strings, not booleans."""
        assert Fields({"k": value}).number("k") == expected

    def test_integer_rejects_non_finite_strings(self) -> None:
        """integer() returns None for "INF" instead of raising OverflowError."""
        assert Fields({"k": "INF"}).integer("k") is None

    def test_integer_rounds(self) -> None:
        """integer() rounds integral-looking values."""
        assert Fields({"k": 164.6}).integer("k") == 165
        assert Fields({}).integer("k") is None

    def test_flag(self) -> None:
        """flag() is True only for a literal True."""
        assert Fields({"a": True, "b": 1, "c": "true"}).flag("a") is True
        assert Fields({"a": True, "b": 1, "c": "true"}).flag("b") is False
        assert Fields({"a": True, "b": 1, "c": "true"}).flag("c") is False

    def test_has(self) -> None:
        """has() ignores keys holding None."""
        fields = Fields({"a": None, "b": 0})

        assert not fields.has("a")
        assert fields.has("b")
        assert not fields.has("c")

    def test_nested_accessors(self) -> None:
        """mapping, records, numbers, and strings filter by element type."""
        fields = Fields(
            {
                "m": {"x": 1},
                "r": [{"a": 1}, 2, {"b": 2}],
                "n": [1, "2", 3.5, True],
                "s": ["a", 1, "b"],
                "bad": "nope",
            }
        )

        assert fields.mapping("m") is not None
        assert fields.mapping("bad") is None
        assert [r.raw for r in fields.records("r")] == [{"a": 1}, {"b": 2}]
        assert fields.records("bad") == []
        assert fields.numbers("n") == [1.0, 3.5]
        assert fields.numbers("bad") == []
        assert fields.strings("s") == ["a", "b"]
        assert fields.strings("bad") == []

    @pytest.mark.parametrize(
        ("value", "expected"),
        [
            (datetime(2026, 1, 2, 3, 4, tzinfo=UTC), datetime(2026, 1, 2, 3, 4, tzinfo=UTC)),
            (datetime(2026, 1, 2, 3, 4), datetime(2026, 1, 2, 3, 4, tzinfo=UTC)),  # noqa: DTZ001 - naive input under test
            ("2026-01-02T03:04:00.000Z", datetime(2026, 1, 2, 3, 4, tzinfo=UTC)),
            ("2026-01-02T03:04:00", datetime(2026, 1, 2, 3, 4, tzinfo=UTC)),
            ("not a date", None),
            ("", None),
            (5, None),
        ],
    )
    def test_timestamp(self, value: object, expected: datetime | None) -> None:
        """timestamp() accepts decoded dates and ISO strings, assuming UTC when naive."""
        assert Fields({"k": value}).timestamp("k") == expected

    @pytest.mark.parametrize(
        ("value", "expected"),
        [
            ("2026-10-05", date(2026, 10, 5)),
            ("2026-13-05", None),
            ("2026-10-05T23:00:00Z", date(2026, 10, 5)),
            (datetime(2026, 10, 5, tzinfo=UTC), date(2026, 10, 5)),
            (None, None),
        ],
    )
    def test_day(self, value: object, expected: date | None) -> None:
        """day() accepts plain dates, timestamps, and decoded dates."""
        assert Fields({"k": value}).day("k") == expected

    def test_wrap(self) -> None:
        """wrap() only wraps dicts."""
        assert Fields.wrap({"a": 1}) is not None
        assert Fields.wrap([1]) is None
