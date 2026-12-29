# /// script
# requires-python = ">=3.14"
# dependencies = []
# ///
"""Strip personal data from a captured Rouvy turbo-stream response so it can be committed.

Usage: uv run scripts/sanitize_fixture.py <captured.txt> <output.txt>
"""

from __future__ import annotations

import json
import math
import re
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import TYPE_CHECKING, Final

if TYPE_CHECKING:
    from collections.abc import Mapping

type Slot = int | str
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
        "timezone",
        "userTimezone",
        "browserTimezone",
    }
)
SECRET_CONTAINER_KEYS: Final = frozenset({"ENV", "requestInfo", "notificationsPromise"})
MEDIA_MARKERS: Final = ("firebasestorage", "token=", "activity_media", "/o/")
MIN_TOKEN_LENGTH: Final = 6  # shorter values are too generic to scrub inside other strings
BIRTH_DATE: Final = "1990-01-01"
BIRTH_DATE_MS: Final = 631152000000  # 1990-01-01T00:00:00Z
PLACEHOLDERS: Final = {
    "email": "rider@example.com",
    "userName": "test-rider",
    "username": "test-rider",
    "currentUsername": "test-rider",
    "timezone": "Europe/Amsterdam",
    "userTimezone": "Europe/Amsterdam",
    "browserTimezone": "Europe/Amsterdam",
}
REDACTED: Final = "redacted"
# Too common to replace wherever the same text appears, such as a route's country
PROFILE_TEXTS: Final = {
    "ageGroup": "40-44",
    "gender": "FEMALE",
    "countryIsoCode": "NL",
    "countryCode": "NL",
}
MEDIA_URL: Final = "https://example.invalid/media.jpg"
# Made-up values. Zero and empty values mean "not set", so they are kept.
PROFILE_NUMBERS: Final = {
    "weight": 72,
    "height": 175,
    "ftp": 210,
    "estimateFtp": 210,
    "maxHeartRate": 185,
    "currentPoints": 1100,
}
ZONE_NUMBERS: Final = {
    "power": {"value": 210, "estimateValue": 210},
    "heartRate": {"value": 185, "estimateValue": 185},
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
WEEKLY_TOTALS: Final = {**ACTIVITY_TOTALS, "trainingScore": 40, "activityCount": 2}
PERIOD_TOTALS: Final[dict[str, dict[str, float]]] = {
    "yearly": {
        "Duration": 7200,
        "Ascent": 500,
        "Distance": 60000,
        "LongestRide": 12000,
        "Energy": 1500,
        "Activities": 12,
    },
    "monthly": {
        "Duration": 1800,
        "Ascent": 120,
        "Distance": 15000,
        "LongestRide": 9000,
        "Energy": 400,
        "Activities": 3,
    },
}
ACTIVITY_START: Final = datetime(2026, 1, 31, 10, 0, tzinfo=UTC)
ACTIVITY_LISTS: Final = ("activities", "outdoorActivities")
LEVEL_TIME: Final = "2026-01-01 10:00:00"
NOTIFICATION_TEXTS: Final = {
    "id": "notification",
    "createdAt": "2026-01-31T11:00:00.000000",
    "title": "Notification",
    "message": "Message",
    "imageUrl": MEDIA_URL,
    "subImageUrl": MEDIA_URL,
    "webActionUrl": "https://example.invalid/action",
    "appActionUrl": "https://example.invalid/action",
}
# Typed values whose arguments are literals, not references
LITERAL_TAGS: Final = frozenset({"D", "P", "U", "B", "Y", "R"})


class TurboDocument:
    """A turbo-stream body whose references can be pointed at new values.

    The format stores equal values once, so changing a stored value would change every
    field that shares it. Replacements are stored as new values instead, and values that
    nothing refers to any more are left out when rendering.
    """

    def __init__(self, text: str) -> None:
        self._prefixes: list[str] = []
        self._chunks: list[list[int] | int] = []
        self.values: list[Flat] = []
        self._replaced: dict[tuple[int, Slot], Flat] = {}
        self._replaced_roots: dict[int, Flat] = {}
        self._deferred: dict[int, int] = {}
        for number, line in enumerate(text.strip().splitlines()):
            prefix, body = line.split(":", 1) if number else ("", line)
            chunk = json.loads(body)
            self._prefixes.append(f"{prefix}:" if number else "")
            if number:
                self._deferred[int(prefix[1:])] = number
            if isinstance(chunk, list):
                start = len(self.values)
                self.values.extend(self._normalized(value) for value in chunk)
                self._chunks.append(list(range(start, len(self.values))))
            else:
                self._chunks.append(chunk)

    def at(self, index: int) -> Flat:
        """Return the raw value at an index, or None for sentinels."""
        return self.values[index] if 0 <= index < len(self.values) else None

    def slots(self, owner: int) -> list[tuple[Slot, int]]:
        """Return each place where a container refers to a value, without object keys."""
        value = self.at(owner)
        if isinstance(value, dict):
            return [(k, i) for k, i in value.items() if isinstance(i, int)]
        if isinstance(value, list) and not self._is_literal(value):
            return [(n, i) for n, i in enumerate(value) if isinstance(i, int)]
        return []

    def targets(self, owner: int) -> list[tuple[Slot, int]]:
        """Return the slots of a container with deferred values and aliases resolved."""
        return [(slot, self._follow(index)) for slot, index in self.slots(owner)]

    def replace(self, owner: int, slot: Slot, value: Flat) -> None:
        """Point one reference at a new value, in place of a deferred value or alias."""
        self._replaced[owner, slot] = value

    def roots(self) -> list[tuple[int, int]]:
        """Return the number of each line and the index of the value it holds."""
        return [(number, self.root(number)) for number in range(len(self._chunks))]

    def root(self, line: int) -> int:
        """Return the index of the value that a line holds."""
        chunk = self._chunks[line]
        return chunk if isinstance(chunk, int) else chunk[0]

    def replace_root(self, line: int, value: Flat) -> None:
        """Make a line hold a new value."""
        self._replaced_roots[line] = value

    def render(self) -> str:
        """Return the body with replacements applied and unused values left out.

        Call this once: it changes the document.
        """
        additions = self._apply()
        used, live = self._reachable()
        order: list[int] = []
        lines: dict[int, list[int] | int] = {}
        for number, chunk in enumerate(self._chunks):
            if isinstance(chunk, int):
                if number in live:
                    lines[number] = chunk
                continue
            kept = [i for i in [*chunk, *additions.get(number, [])] if i in used]
            order.extend(kept)
            if kept:
                lines[number] = kept
        position = {old: new for new, old in enumerate(order)}
        rendered = {
            number: position.get(line, line)
            if isinstance(line, int)
            else [self._renumber(self.values[i], position) for i in line]
            for number, line in lines.items()
        }
        return "".join(
            f"{self._prefixes[number]}{json.dumps(body, separators=(',', ':'))}\n"
            for number, body in rendered.items()
        )

    # Internals

    def _follow(self, index: int) -> int:
        """Return the index that a deferred value or an alias leads to."""
        seen: set[int] = set()
        while index not in seen:
            seen.add(index)
            match self.at(index):
                case ["P", *_] as promise if (line := self._line_of(promise)) is not None:
                    if self._prefixes[line].startswith("E"):
                        break
                    index = self.root(line)
                case ["Z", int() as target, *_]:
                    index = target
                case _:
                    break
        return index

    def _line_of(self, value: Flat) -> int | None:
        """Return the line that settles a promise, or None for other values."""
        match value:
            case ["P", int() | str() as promise, *_]:
                return self._deferred.get(int(promise))
            case _:
                return None

    @classmethod
    def _normalized(cls, value: Flat) -> Flat:
        """Return a container with references written as text turned into numbers."""
        if isinstance(value, dict):
            return {key: cls._reference(target) for key, target in value.items()}
        if isinstance(value, list) and value and not cls._is_literal(value):
            # A string in first place is the tag of a typed value
            first = value[0] if isinstance(value[0], str) else cls._reference(value[0])
            return [first, *(cls._reference(target) for target in value[1:])]
        return value

    @staticmethod
    def _reference(target: Flat) -> Flat:
        """Return a reference as a number when it is written as text."""
        if isinstance(target, str) and target.lstrip("-").isdigit():
            return int(target)
        return target

    @staticmethod
    def _is_literal(value: list[Flat]) -> bool:
        """Tell whether a list is a typed value that holds no references."""
        return bool(value) and isinstance(value[0], str) and value[0] in LITERAL_TAGS

    def _apply(self) -> dict[int, list[int]]:
        """Store new values and redirect references; return the new indices per chunk."""
        chunk_of = {
            index: number
            for number, chunk in enumerate(self._chunks)
            if isinstance(chunk, list)
            for index in chunk
        }
        additions: dict[int, list[int]] = {}
        stored: dict[tuple[int, str], int] = {}
        for (owner, slot), value in self._replaced.items():
            current = dict(self.slots(owner))[slot]
            if json.dumps(self.at(self._follow(current))) == json.dumps(value):
                continue
            number = chunk_of[owner]
            identity = (number, json.dumps(value))
            if identity not in stored:
                stored[identity] = len(self.values)
                additions.setdefault(number, []).append(len(self.values))
                self.values.append(value)
            self._redirect(self.values[owner], slot, stored[identity])
        roots = dict(self.roots())
        for number, value in self._replaced_roots.items():
            if json.dumps(self.at(roots[number])) == json.dumps(value):
                continue
            chunk = self._chunks[number]
            self._chunks[number] = [len(self.values), *(chunk if isinstance(chunk, list) else [])]
            self.values.append(value)
        return additions

    @staticmethod
    def _redirect(container: Flat, slot: Slot, index: int) -> None:
        """Point one slot of an object or array at another value."""
        match container, slot:
            case dict(), str():
                container[slot] = index
            case list(), int():
                container[slot] = index
            case _:
                msg = f"Slot {slot!r} does not fit its container"
                raise TypeError(msg)

    def _reachable(self) -> tuple[set[int], set[int]]:
        """Return the indices and lines that the first line's root leads to."""
        pending = [self.root(0)]
        used: set[int] = set()
        live = {0}
        while pending:
            index = pending.pop()
            if index in used or not 0 <= index < len(self.values):
                continue
            used.add(index)
            pending.extend(target for _, target in self.slots(index))
            value = self.values[index]
            if isinstance(value, dict):
                pending.extend(int(key[1:]) for key in value)
            line = self._line_of(value)
            if line is not None:
                live.add(line)
                pending.append(self.root(line))
        return used, live

    def _renumber(self, value: Flat, position: dict[int, int]) -> Flat:
        """Return a value whose references follow the new order."""
        if isinstance(value, dict):
            return {
                f"_{position[int(key[1:])]}": self._moved(target, position)
                for key, target in value.items()
            }
        if isinstance(value, list) and not self._is_literal(value):
            return [self._moved(target, position) for target in value]
        return value

    @staticmethod
    def _moved(target: Flat, position: dict[int, int]) -> Flat:
        """Return the new index of a reference; sentinels stay as they are."""
        return position.get(target, target) if isinstance(target, int) else target


class FixtureSanitizer:
    """Replace personal values in every line of a turbo-stream body."""

    def __init__(self, text: str) -> None:
        self._text = text
        self._document = TurboDocument(text)

    def sanitize(self) -> str:
        """Return the sanitized body."""
        self._document = TurboDocument(self._text)
        self._scrub_strings()
        objects = [i for i, v in enumerate(self._document.values) if isinstance(v, dict)]
        for number, activity in enumerate(self._activities(objects), start=1):
            self._replace_activity(activity, number)
        for owner in objects:
            self._replace_profile(owner)
            self._replace_totals(owner)
            self._replace_history(owner)
        return self._document.render()

    # Internals

    def _activities(self, objects: list[int]) -> list[int]:
        """Return the objects that describe a recorded activity."""
        listed = {
            item
            for owner in objects
            for key in ACTIVITY_LISTS
            for _, item in self._document.targets(self._child(owner, key))
        }
        return [i for i in objects if i in listed or "startUTC" in self._fields(i)]

    def _scrub_strings(self) -> None:
        """Replace sensitive strings wherever they are a value, never where they are a key."""
        replacements = self._replacements()
        tokens = [
            v for v in sorted(replacements, key=len, reverse=True) if len(v) >= MIN_TOKEN_LENGTH
        ]
        for owner in range(len(self._document.values)):
            for slot, index in self._document.slots(owner):
                value = self._document.at(index)
                if isinstance(value, str):
                    self._document.replace(owner, slot, self._scrub(value, replacements, tokens))
        for line, index in self._document.roots():
            value = self._document.at(index)
            if isinstance(value, str):
                scrubbed = self._scrub(value, replacements, tokens)
                if scrubbed != value:
                    self._document.replace_root(line, scrubbed)

    def _replacements(self) -> dict[str, str]:
        """Map each sensitive string to its placeholder."""
        found: dict[str, str] = {}
        visited: set[int] = set()
        for owner in range(len(self._document.values)):
            for key, (_, index) in self._fields(owner).items():
                if key in SENSITIVE_KEYS:
                    self._mark(index, found, PLACEHOLDERS.get(key, REDACTED))
                elif key in SECRET_CONTAINER_KEYS:
                    self._mark_container(index, found, visited)
        return found

    def _mark(self, index: int, found: dict[str, str], placeholder: str = REDACTED) -> None:
        """Record a sensitive string value."""
        value = self._document.at(index)
        if not isinstance(value, str) or value in {"", REDACTED}:
            return
        if placeholder == REDACTED:
            found.setdefault(value, placeholder)
        else:
            found[value] = placeholder

    def _mark_container(self, index: int, found: dict[str, str], visited: set[int]) -> None:
        """Record every string inside a secret container, which may contain itself."""
        if isinstance(self._document.at(index), dict) and index not in visited:
            visited.add(index)
            for _, item in self._document.targets(index):
                self._mark(item, found)
                self._mark_container(item, found, visited)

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

    def _replace_activity(self, activity: int, number: int) -> None:
        """Replace the identity, time, route, and results of one activity."""
        start = ACTIVITY_START - timedelta(days=number - 1)
        texts = {
            "id": f"activity-{number}",
            "title": f"Route {number}",
            "startUTC": start.strftime("%Y-%m-%dT%H:%M:%S.000Z"),
            "startDateDisplay": start.strftime("%b %d, %Y, %I:%M %p UTC"),
            "routeId": str(1000 + number),
            "workoutId": str(2000 + number),
            "routeThumbnail": MEDIA_URL,
        }
        self._replace_texts(activity, texts, start)
        self._replace_numbers(activity, ACTIVITY_NUMBERS, step=number)
        self._replace_numbers(self._child(activity, "total"), ACTIVITY_TOTALS, step=number)
        self._replace_texts(self._child(activity, "routeDetails"), {"thumbnail": MEDIA_URL})

    def _replace_profile(self, owner: int) -> None:
        """Replace body metrics, zone settings, demographics, and the birth date."""
        self._replace_texts(owner, PROFILE_TEXTS)
        self._replace_numbers(owner, PROFILE_NUMBERS)
        fields = self._fields(owner)
        if "birthDate" in fields:
            slot, index = fields["birthDate"]
            match self._document.at(index):
                case ["D", *_]:
                    self._document.replace(owner, slot, ["D", BIRTH_DATE_MS])
                case str(value) if value:
                    self._document.replace(owner, slot, BIRTH_DATE)
        for zone, numbers in ZONE_NUMBERS.items():
            self._replace_numbers(self._child(owner, zone), numbers)

    def _replace_totals(self, owner: int) -> None:
        """Replace yearly, monthly, and weekly totals."""
        for period, totals in PERIOD_TOTALS.items():
            for _, total in self._document.targets(self._child(owner, period)):
                kind = self._document.at(self._child(total, "type"))
                if isinstance(kind, str) and kind in totals:
                    self._replace_numbers(total, {"value": totals[kind]})
        for _, kind_totals in self._document.targets(self._child(owner, "activityTypeStats")):
            self._replace_numbers(kind_totals, WEEKLY_TOTALS)
        if "activityTypeStats" in self._fields(owner):
            for _, metric in self._document.targets(self._child(owner, "metrics")):
                self._replace_numbers(metric, {"value": 10})

    def _replace_history(self, owner: int) -> None:
        """Replace notifications and the times of reached levels."""
        fields = self._fields(owner)
        if fields.keys() & {"userImpression", "teaser", "webActionUrl"}:
            self._replace_texts(owner, NOTIFICATION_TEXTS)
            for child in ("teaser", "notificationCenter"):
                self._replace_texts(self._child(owner, child), NOTIFICATION_TEXTS)
        levels = {key: LEVEL_TIME for key in fields if re.fullmatch(r"level-\d+", key)}
        if "points" in fields:
            levels["completed"] = LEVEL_TIME
        self._replace_texts(owner, levels)

    def _replace_texts(
        self, owner: int, texts: Mapping[str, str], moment: datetime = ACTIVITY_START
    ) -> None:
        """Replace strings other than empty ones, and dates sent as typed values."""
        for key, (slot, index) in self._fields(owner).items():
            if key not in texts:
                continue
            match self._document.at(index):
                case str(value) if value:
                    self._document.replace(owner, slot, texts[key])
                case ["D", *_]:
                    self._document.replace(owner, slot, ["D", int(moment.timestamp() * 1000)])

    def _replace_numbers(self, owner: int, numbers: Mapping[str, float], step: int = 0) -> None:
        """Replace numbers other than zero, and keep them whole, fractional, or text."""
        for key, (slot, index) in self._fields(owner).items():
            value = self._document.at(index)
            if key not in numbers or isinstance(value, bool):
                continue
            varied = numbers[key] * (1 + step / 100)
            if isinstance(value, str) and self._is_number(value):
                self._document.replace(owner, slot, str(self._like(varied, whole="." not in value)))
            elif isinstance(value, int | float) and value != 0:
                self._document.replace(
                    owner, slot, self._like(varied, whole=isinstance(value, int))
                )

    @staticmethod
    def _is_number(text: str) -> bool:
        """Tell whether a string holds a finite number other than zero."""
        try:
            number = float(text)
        except ValueError:
            return False
        return math.isfinite(number) and number != 0

    @staticmethod
    def _like(number: float, *, whole: bool) -> int | float:
        """Round a made-up number to the form of the captured one."""
        return round(number) if whole else round(number + 0.05, 2)

    def _child(self, owner: int, key: str) -> int:
        """Return the index of a field's value, or a sentinel when there is no such field."""
        return self._fields(owner).get(key, ("", -1))[1]

    def _fields(self, owner: int) -> dict[str, tuple[Slot, int]]:
        """Return an object's key names mapped to their slot and value index."""
        fields: dict[str, tuple[Slot, int]] = {}
        if isinstance(self._document.at(owner), dict):
            for slot, index in self._document.targets(owner):
                key = self._document.at(int(str(slot)[1:]))
                if isinstance(key, str):
                    fields[key] = (slot, index)
        return fields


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
