# /// script
# requires-python = ">=3.14"
# dependencies = []
# ///
"""Strip personal data from a captured Rouvy turbo-stream response so it can be committed.

Usage: uv run scripts/sanitize_fixture.py <captured.txt> <output.txt>
"""

from __future__ import annotations

import json
import re
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import TYPE_CHECKING, Final

if TYPE_CHECKING:
    from collections.abc import Mapping

type Flat = bool | int | float | str | list[Flat] | dict[str, Flat] | None

SENSITIVE_KEYS: Final = frozenset(
    {
        "email",
        "userName",
        "username",
        "currentUsername",
        "firebaseUid",
        "userId",
        "uid",
        "firstName",
        "lastName",
        "avatarUrl",
        "avatar",
        "team",
        "redirectUrl",
        "ageGroup",
        "gender",
        "countryIsoCode",
        "countryCode",
        "timezone",
        "userTimezone",
        "browserTimezone",
    }
)
SECRET_CONTAINER_KEYS: Final = frozenset({"ENV", "requestInfo", "notificationsPromise"})
MEDIA_MARKERS: Final = ("firebasestorage", "token=", "activity_media", "/o/")
MIN_TOKEN_LENGTH: Final = 6  # shorter values are too generic to scrub inside other strings
BIRTH_DATE_MS: Final = 631152000000  # 1990-01-01T00:00:00Z
PLACEHOLDERS: Final = {
    "email": "rider@example.com",
    "userName": "test-rider",
    "username": "test-rider",
    "currentUsername": "test-rider",
    "ageGroup": "40-44",
    "gender": "FEMALE",
    "countryIsoCode": "NL",
    "countryCode": "NL",
    "timezone": "Europe/Amsterdam",
    "userTimezone": "Europe/Amsterdam",
    "browserTimezone": "Europe/Amsterdam",
}
REDACTED: Final = "redacted"
MEDIA_URL: Final = "https://example.invalid/media.jpg"
# Made-up values, written to the exact entry because numbers are not unique strings
PROFILE_NUMBERS: Final = {
    "weight": 72,
    "height": 175,
    "ftp": 210,
    "estimateFtp": 210,
    "maxHeartRate": 185,
    "currentPoints": 1100,
}
ACTIVITY_NUMBERS: Final = {
    "routeEstimatedTimeSec": 1800,
    "trainingScore": 40,
    "experience": 100,
    "coins": 50,
}
ACTIVITY_TOTALS: Final = {
    "distM": 10000,
    "elevM": 100,
    "kCal": 300,
    "movingTimeSec": 1500,
    "longestRide": 10000,
    "tss": 30,
    "if": 0.8,
}
PERIOD_TOTALS: Final[dict[str, dict[str, float]]] = {
    "yearly": {
        "Duration": 7200,
        "Ascent": 500,
        "Distance": 60000,
        "LongestRide": 12000,
        "Energy": 1500,
    },
    "monthly": {
        "Duration": 1800,
        "Ascent": 120,
        "Distance": 15000,
        "LongestRide": 9000,
        "Energy": 400,
    },
}
ACTIVITY_START: Final = datetime(2026, 1, 31, 10, 0, tzinfo=UTC)


class FixtureSanitizer:
    """Replace personal strings in every line of a turbo-stream body."""

    def __init__(self, text: str) -> None:
        self._lines = [
            json.loads(line.partition(":")[2]) if i else json.loads(line)
            for i, line in enumerate(text.strip().splitlines())
        ]
        self._prefixes = [line.partition(":")[0] for line in text.strip().splitlines()]
        self._values: list[Flat] = []
        for chunk in self._lines:
            if isinstance(chunk, list):
                self._values.extend(chunk)

    def sanitize(self) -> str:
        """Return the sanitized body."""
        replacements = self._replacements()
        tokens = [v for v in replacements if len(v) >= MIN_TOKEN_LENGTH]
        cleaned: list[Flat] = [
            self._scrub(value, replacements, tokens) if isinstance(value, str) else value
            for value in self._values
        ]
        for index in self._birth_dates():
            cleaned[index] = ["D", BIRTH_DATE_MS]
        for index, made_up in self._made_up_values().items():
            cleaned[index] = made_up
        return self._render(cleaned)

    # Internals

    def _replacements(self) -> dict[str, str]:
        """Map each sensitive string to its placeholder."""
        found: dict[str, str] = {}
        for key, value_index in self._entries():
            if key in SENSITIVE_KEYS:
                self._mark(value_index, found, PLACEHOLDERS.get(key, REDACTED))
            elif key in SECRET_CONTAINER_KEYS:
                self._mark_container(value_index, found)
        for number, activity in enumerate(self._activities(), start=1):
            self._mark(activity.get("title", -1), found, f"Route {number}")
            self._mark(activity.get("id", -1), found, f"activity-{number}")
        return found

    def _made_up_values(self) -> dict[int, Flat]:
        """Map value indices to made-up activity, history, and profile values."""
        made_up: dict[int, Flat] = {}
        for number, activity in enumerate(self._activities(), start=1):
            self._replace_activity(activity, number, made_up)
        for fields in self._objects():
            self._replace_period_totals(fields, made_up)
            self._replace_history(fields, made_up)
        # Last, so that a number shared with an activity ends up as the profile value
        for fields in self._objects():
            self._replace_numbers(fields, PROFILE_NUMBERS, made_up)
        return made_up

    def _activities(self) -> list[dict[str, int]]:
        """Return the objects that describe a recorded activity."""
        return [f for f in self._objects() if "startUTC" in f and "total" in f]

    def _replace_activity(
        self, activity: dict[str, int], number: int, made_up: dict[int, Flat]
    ) -> None:
        """Replace the time, route, and results of one activity."""
        start = ACTIVITY_START - timedelta(days=number - 1)
        texts = {
            "startUTC": start.strftime("%Y-%m-%dT%H:%M:%S.000Z"),
            "startDateDisplay": start.strftime("%b %d, %Y, %I:%M %p UTC"),
            "routeId": str(1000 + number),
            "workoutId": str(2000 + number),
            "routeThumbnail": MEDIA_URL,
        }
        for key, text in texts.items():
            self._replace_text(activity.get(key, -1), text, made_up)
        details = self._fields(activity.get("routeDetails", -1))
        self._replace_text(details.get("thumbnail", -1), MEDIA_URL, made_up)
        self._replace_numbers(activity, ACTIVITY_NUMBERS, made_up, step=number)
        self._replace_numbers(
            self._fields(activity["total"]), ACTIVITY_TOTALS, made_up, step=number
        )

    def _replace_period_totals(self, fields: dict[str, int], made_up: dict[int, Flat]) -> None:
        """Replace the yearly and monthly totals."""
        for period, totals in PERIOD_TOTALS.items():
            entries = self._at(fields.get(period, -1))
            for index in entries if isinstance(entries, list) else ():
                total = self._fields(index) if isinstance(index, int) else {}
                kind = self._at(total.get("type", -1))
                if isinstance(kind, str) and kind in totals:
                    self._replace_numbers(total, {"value": totals[kind]}, made_up)

    def _replace_history(self, fields: dict[str, int], made_up: dict[int, Flat]) -> None:
        """Replace the times of notifications and reached levels."""
        if "userImpression" in fields:
            self._replace_text(fields.get("id", -1), "notification", made_up)
            self._replace_text(fields.get("createdAt", -1), "2026-01-31T11:00:00.000000", made_up)
        for key in ("webActionUrl", "appActionUrl"):
            self._replace_text(fields.get(key, -1), "https://example.invalid/action", made_up)
        for key, index in fields.items():
            if re.fullmatch(r"level-\d+", key):
                self._replace_text(index, "2026-01-01 10:00:00", made_up)

    def _replace_text(self, index: int, text: str, made_up: dict[int, Flat]) -> None:
        """Replace a non-empty string."""
        value = self._at(index)
        if isinstance(value, str) and value:
            made_up[index] = text

    def _replace_numbers(
        self,
        fields: dict[str, int],
        numbers: Mapping[str, float],
        made_up: dict[int, Flat],
        step: int = 0,
    ) -> None:
        """Replace numbers other than zero, and keep them whole or fractional."""
        for key, number in numbers.items():
            index = fields.get(key, -1)
            value = self._at(index)
            if isinstance(value, bool) or not isinstance(value, int | float) or not value:
                continue
            varied = number * (1 + step / 100)
            made_up[index] = round(varied) if isinstance(value, int) else round(varied + 0.05, 2)

    def _objects(self) -> list[dict[str, int]]:
        """Return every object as key names mapped to value indices."""
        return [self._fields(i) for i, v in enumerate(self._values) if isinstance(v, dict)]

    def _fields(self, index: int) -> dict[str, int]:
        """Return an object's key names mapped to value indices."""
        value = self._at(index)
        fields: dict[str, int] = {}
        for encoded_key, value_index in value.items() if isinstance(value, dict) else ():
            key = self._at(int(encoded_key[1:]))
            if isinstance(key, str) and isinstance(value_index, int):
                fields[key] = value_index
        return fields

    def _entries(self) -> list[tuple[str, int]]:
        """Return (key, value index) for every object entry."""
        return [entry for fields in self._objects() for entry in fields.items()]

    def _mark(self, index: int, found: dict[str, str], placeholder: str = REDACTED) -> None:
        """Record a sensitive string value."""
        value = self._at(index)
        if not isinstance(value, str) or value in {"", REDACTED}:
            return
        if placeholder == REDACTED:
            found.setdefault(value, placeholder)
        else:
            found[value] = placeholder

    def _mark_container(self, index: int, found: dict[str, str]) -> None:
        """Record every string inside a secret container."""
        value = self._at(index)
        if isinstance(value, dict):
            for item in value.values():
                if isinstance(item, int):
                    self._mark(item, found)
                    self._mark_container(item, found)

    def _birth_dates(self) -> list[int]:
        """Return indices of birth date values."""
        return [
            i for key, i in self._entries() if key == "birthDate" and isinstance(self._at(i), list)
        ]

    def _at(self, index: int) -> Flat:
        """Return the raw value at an index, or None for sentinels."""
        return self._values[index] if 0 <= index < len(self._values) else None

    @staticmethod
    def _scrub(value: str, replacements: dict[str, str], tokens: list[str]) -> str:
        """Replace a sensitive string or any sensitive token inside it."""
        if value in replacements:
            return replacements[value]
        if value.startswith("http") and any(m in value for m in MEDIA_MARKERS):
            return MEDIA_URL
        for token in tokens:
            if token in value:
                value = value.replace(token, replacements[token])
        return value

    def _render(self, cleaned: list[Flat]) -> str:
        """Re-split values into the original lines."""
        out: list[str] = []
        offset = 0
        for prefix, chunk in zip(self._prefixes, self._lines, strict=True):
            if isinstance(chunk, list):
                body = json.dumps(cleaned[offset : offset + len(chunk)], separators=(",", ":"))
                offset += len(chunk)
            else:
                body = json.dumps(chunk)
            out.append(body if prefix == self._prefixes[0] and not out else f"{prefix}:{body}")
        return "\n".join(out) + "\n"


class Application:
    """Command-line entry point."""

    @classmethod
    def main(cls) -> None:
        """Sanitize argv[1] into argv[2]."""
        source, target = Path(sys.argv[1]), Path(sys.argv[2])
        sanitized = FixtureSanitizer(source.read_text(encoding="utf-8")).sanitize()
        target.write_text(sanitized, encoding="utf-8")
        sys.stdout.write(f"Wrote {target}\n")


if __name__ == "__main__":
    Application.main()
