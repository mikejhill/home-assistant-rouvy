"""Typed access to the objects Rouvy answers with."""

from __future__ import annotations

import math
from collections.abc import Mapping
from datetime import UTC, date, datetime
from typing import Final

_DISPLAY_FORMAT: Final = "%b %d, %Y, %I:%M %p UTC"


class Fields:
    """Typed, forgiving accessors over one object, by the names Rouvy uses."""

    def __init__(self, data: Mapping[str, object]) -> None:
        self._data = data

    @classmethod
    def wrap(cls, value: object) -> Fields | None:
        """Return Fields for a dict value, otherwise None."""
        return cls(value) if isinstance(value, dict) else None

    @property
    def raw(self) -> Mapping[str, object]:
        """Return the underlying mapping."""
        return self._data

    def has(self, key: str) -> bool:
        """Return True when the key exists with a non-null value."""
        return self._data.get(key) is not None

    def text(self, key: str) -> str | None:
        """Return a non-empty string value."""
        value = self._data.get(key)
        return value if isinstance(value, str) and value else None

    def integer(self, key: str) -> int | None:
        """Return an integer value, accepting integral floats and numeric strings."""
        number = self.number(key)
        return round(number) if number is not None else None

    def number(self, key: str) -> float | None:
        """Return a finite numeric value as float."""
        value = self._data.get(key)
        if isinstance(value, bool):
            return None
        if isinstance(value, int | float):
            return float(value) if math.isfinite(value) else None
        if isinstance(value, str):
            try:
                parsed = float(value)
            except ValueError:
                return None
            return parsed if math.isfinite(parsed) else None
        return None

    def flag(self, key: str) -> bool:
        """Return a boolean value, treating anything but True as False."""
        return self._data.get(key) is True

    def mapping(self, key: str) -> Fields | None:
        """Return a nested object."""
        return Fields.wrap(self._data.get(key))

    def records(self, key: str) -> list[Fields]:
        """Return the object elements of a nested list."""
        value = self._data.get(key)
        if not isinstance(value, list):
            return []
        return [Fields(item) for item in value if isinstance(item, dict)]

    def numbers(self, key: str) -> list[float]:
        """Return the numeric elements of a nested list."""
        value = self._data.get(key)
        if not isinstance(value, list):
            return []
        return [float(v) for v in value if isinstance(v, int | float) and not isinstance(v, bool)]

    def strings(self, key: str) -> list[str]:
        """Return the string elements of a nested list."""
        value = self._data.get(key)
        return [v for v in value if isinstance(v, str)] if isinstance(value, list) else []

    def timestamp(self, key: str) -> datetime | None:
        """Return an aware datetime from a decoded date, ISO-8601, or Rouvy display string."""
        value = self._data.get(key)
        if isinstance(value, datetime):
            return value if value.tzinfo else value.replace(tzinfo=UTC)
        if not isinstance(value, str) or not value:
            return None
        try:
            parsed = datetime.fromisoformat(value)
        except ValueError:
            return self._display_timestamp(value)
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)

    @staticmethod
    def _display_timestamp(value: str) -> datetime | None:
        """Parse the display format Rouvy uses in some payloads: ``Sep 28, 2026, 12:00 AM UTC``."""
        try:
            parsed = datetime.strptime(value, _DISPLAY_FORMAT)  # noqa: DTZ007 - suffix is always UTC
        except ValueError:
            return None
        return parsed.replace(tzinfo=UTC)

    def day(self, key: str) -> date | None:
        """Return a calendar date from a decoded date or an ISO-8601 string."""
        value = self._data.get(key)
        if isinstance(value, str) and len(value) == len("YYYY-MM-DD"):
            try:
                return date.fromisoformat(value)
            except ValueError:
                return None
        stamp = self.timestamp(key)
        return stamp.date() if stamp else None
