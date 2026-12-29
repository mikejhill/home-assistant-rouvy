"""Tests for the fixture sanitizer script."""

from __future__ import annotations

import importlib.util
import sys
from datetime import UTC, datetime
from pathlib import Path
from types import ModuleType
from typing import Final

import pytest

from rouvy_api import Payload
from tests.support.rouvy_payloads import FIXTURES_DIR
from tests.support.turbo_encoder import EncodedValue, TurboStreamEncoder

ROOT = Path(__file__).resolve().parents[2]
PROFILE: Final[dict[str, EncodedValue]] = {
    "weight": 61.5,
    "height": 199,
    "ftp": 333,
    "estimateFtp": 334,
    "maxHeartRate": 201,
    "gender": "OTHER",
    "countryIsoCode": "ZZ",
    "timezone": "Antarctica/Troll",
    "ageGroup": "90-94",
    "birthDate": datetime(1931, 5, 6, tzinfo=UTC),
    "userName": "someone-else",
}


class SanitizerModule:
    """Load scripts/sanitize_fixture.py, which is not part of the installed package."""

    @staticmethod
    def load() -> ModuleType:
        """Import the script as a module."""
        spec = importlib.util.spec_from_file_location(
            "sanitize_fixture_script", ROOT / "scripts" / "sanitize_fixture.py"
        )
        assert spec is not None
        assert spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = module
        spec.loader.exec_module(module)
        return module


@pytest.fixture
def sanitizer() -> ModuleType:
    """The sanitizer script module."""
    return SanitizerModule.load()


def _sanitize(module: ModuleType, value: EncodedValue) -> Payload:
    """Encode a value, sanitize it, and parse the result."""
    text = module.FixtureSanitizer(TurboStreamEncoder().encode(value)).sanitize()
    assert isinstance(text, str)
    return Payload.parse(text)


class TestFixtureSanitizer:
    """Personal values are replaced with made-up ones."""

    @pytest.mark.parametrize("key", sorted(PROFILE))
    def test_profile_value_is_replaced(self, sanitizer: ModuleType, key: str) -> None:
        """No profile field keeps its captured value."""
        payload = _sanitize(sanitizer, {"data": {"userProfile": PROFILE}})

        assert payload.find(key) not in (None, PROFILE[key])

    def test_time_zone_in_request_info_is_replaced(self, sanitizer: ModuleType) -> None:
        """A time zone repeated in the request details does not survive there."""
        page: EncodedValue = {
            "requestInfo": {"hints": {"timeZone": "Antarctica/Troll"}},
            "userProfile": {"timezone": "Antarctica/Troll"},
        }

        assert _sanitize(sanitizer, page).find("timeZone") == "Europe/Amsterdam"

    def test_zero_and_missing_numbers_are_kept(self, sanitizer: ModuleType) -> None:
        """Zero and null say that a value is not set, so they stay."""
        payload = _sanitize(sanitizer, {"userProfile": {"ftp": 0, "weight": None}})

        assert payload.find("ftp") == 0
        assert payload.find("weight") is None

    def test_activity_is_replaced(self, sanitizer: ModuleType) -> None:
        """An activity keeps its shape but not its time, route, or results."""
        activity: dict[str, EncodedValue] = {
            "id": "990101-abcdef",
            "title": "Somewhere Hilly",
            "startUTC": "1999-01-01T01:02:03.000Z",
            "routeId": "77777",
            "total": {"distM": 1234.5, "kCal": 77},
        }
        page: EncodedValue = {
            "activities": [activity],
            "message": "You finished Somewhere Hilly",
            "webActionUrl": "https://example.com/activity/990101-abcdef",
        }

        payload = _sanitize(sanitizer, page)

        assert payload.find("activities") == [
            {
                "id": "activity-1",
                "title": "Route 1",
                "startUTC": "2026-01-31T10:00:00.000Z",
                "routeId": "1001",
                "total": {"distM": 10100.05, "kCal": 303},
            }
        ]
        assert payload.find("message") == "You finished Route 1"
        assert payload.find("webActionUrl") == "https://example.invalid/action"

    def test_history_is_replaced(self, sanitizer: ModuleType) -> None:
        """Totals, notification times, and level times are replaced."""
        page: EncodedValue = {
            "yearly": [{"type": "Distance", "value": 4321.5}],
            "monthly": [{"type": "Distance", "value": 21.5}],
            "notification": {"id": "n-1", "userImpression": None, "createdAt": "1999-01-01"},
            "history": {"level-1": "1999-01-01 01:02:03"},
        }

        payload = _sanitize(sanitizer, page)

        assert payload.find("yearly") == [{"type": "Distance", "value": 60000.05}]
        assert payload.find("monthly") == [{"type": "Distance", "value": 15000.05}]
        assert payload.find("createdAt") == "2026-01-31T11:00:00.000000"
        assert payload.find("history") == {"level-1": "2026-01-01 10:00:00"}

    @pytest.mark.parametrize("fixture", sorted(FIXTURES_DIR.glob("*.txt")), ids=lambda p: p.name)
    def test_committed_fixture_is_sanitized(self, sanitizer: ModuleType, fixture: Path) -> None:
        """Sanitizing a committed fixture again changes nothing."""
        text = fixture.read_text(encoding="utf-8")

        assert sanitizer.FixtureSanitizer(text).sanitize() == text
