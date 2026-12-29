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
from tests.support.turbo_encoder import Deferred, EncodedValue, TurboStreamEncoder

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

    def test_history_is_replaced(self, sanitizer: ModuleType) -> None:
        """Yearly and monthly totals and level times are replaced."""
        page: EncodedValue = {
            "yearly": [{"type": "Distance", "value": 4321.5}],
            "monthly": [{"type": "Distance", "value": 21.5}],
            "history": {"level-1": "1999-01-01 01:02:03"},
            "sublevels": [{"points": 5, "completed": "1999-01-01 01:02:03"}],
        }

        payload = _sanitize(sanitizer, page)

        assert payload.find("yearly") == [{"type": "Distance", "value": 60000.05}]
        assert payload.find("monthly") == [{"type": "Distance", "value": 15000.05}]
        assert payload.find("history") == {"level-1": "2026-01-01 10:00:00"}
        assert payload.find("sublevels") == [{"points": 5, "completed": "2026-01-01 10:00:00"}]

    def test_notification_is_replaced(self, sanitizer: ModuleType) -> None:
        """A notification does not keep the activity it is about."""
        teaser: dict[str, EncodedValue] = {
            "title": "Somewhere Hilly",
            "imageUrl": "https://example.com/routes/77777/thumbnail.png",
            "actions": [{"webActionUrl": "https://example.com/activity/990101-abcdef"}],
        }
        notification: dict[str, EncodedValue] = {
            "id": "n-1",
            "userImpression": None,
            "createdAt": "1999-01-01",
            "notificationCenter": {"message": "You finished", "teaser": teaser},
        }

        payload = _sanitize(sanitizer, {"notification": notification})

        assert payload.find("notification") == {
            "id": "notification",
            "userImpression": None,
            "createdAt": "2026-01-31T11:00:00.000000",
            "notificationCenter": {
                "message": "Message",
                "teaser": {
                    "title": "Notification",
                    "imageUrl": "https://example.invalid/media.jpg",
                    "actions": [{"webActionUrl": "https://example.invalid/action"}],
                },
            },
        }

    def test_weekly_statistics_are_replaced(self, sanitizer: ModuleType) -> None:
        """Weekly results are replaced, and zero stays zero."""
        week: dict[str, EncodedValue] = {
            "activityTypeStats": {
                "ride": {"distM": 21000, "activityCount": 7},
                "workout": {"distM": 0, "activityCount": 0},
            },
            "metrics": [{"title": "Rides", "value": 7}],
        }

        payload = _sanitize(sanitizer, {"data": {"0": week}})

        assert payload.find("activityTypeStats") == {
            "ride": {"distM": 10000, "activityCount": 2},
            "workout": {"distM": 0, "activityCount": 0},
        }
        assert payload.find("metrics") == [{"title": "Rides", "value": 10}]

    def test_zone_settings_are_replaced(self, sanitizer: ModuleType) -> None:
        """Zone settings are replaced, but not the zone boundaries in percent."""
        power: dict[str, EncodedValue] = {"value": 333, "estimateValue": 75, "zones": [55, 75]}
        heart_rate: dict[str, EncodedValue] = {"value": 201, "zones": [60, 65]}
        config: dict[str, EncodedValue] = {"power": power, "heartRate": heart_rate}

        payload = _sanitize(sanitizer, {"config": config})

        assert payload.find("config") == {
            "power": {"value": 210, "estimateValue": 210, "zones": [55, 75]},
            "heartRate": {"value": 185, "zones": [60, 65]},
        }

    def test_shared_values_are_not_changed_elsewhere(self, sanitizer: ModuleType) -> None:
        """A field that happens to hold the same value keeps it, and key names stay."""
        page: EncodedValue = {
            "userProfile": {"weight": 75, "firstName": "training"},
            "zones": [55, 75],
            "training": "WORKOUT",
        }

        payload = _sanitize(sanitizer, page)

        assert payload.find("weight") == 72
        assert payload.find("firstName") == "redacted"
        assert payload.find("zones") == [55, 75]
        assert payload.find("training") == "WORKOUT"

    def test_deferred_strings_are_replaced(self, sanitizer: ModuleType) -> None:
        """A sensitive string that a promise resolves to is replaced as well."""
        page: EncodedValue = {
            "email": "private@example.org",
            "copy": Deferred("private@example.org"),
            "note": Deferred("Sent to private@example.org"),
        }
        text = TurboStreamEncoder().encode(page)

        cleaned = sanitizer.FixtureSanitizer(text).sanitize()

        assert "private" not in cleaned
        assert Payload.parse(cleaned).find("note") == "Sent to rider@example.com"

    def test_partial_activity_is_replaced(self, sanitizer: ModuleType) -> None:
        """An activity without totals, or with a typed date, is still replaced."""
        page: EncodedValue = {
            "activities": [
                {"id": "a-1", "title": "Hilly", "startUTC": datetime(1999, 1, 1, tzinfo=UTC)},
                {"id": "a-2", "title": "Flat"},
            ]
        }

        assert _sanitize(sanitizer, page).find("activities") == [
            {
                "id": "activity-1",
                "title": "Route 1",
                "startUTC": datetime(2026, 1, 31, 10, tzinfo=UTC),
            },
            {"id": "activity-2", "title": "Route 2"},
        ]

    def test_numbers_sent_as_text_are_replaced(self, sanitizer: ModuleType) -> None:
        """A number sent as text is replaced and stays text."""
        profile: EncodedValue = {"weight": "83.2", "ftp": "232", "height": "0"}

        payload = _sanitize(sanitizer, {"userProfile": profile})

        assert payload.find("userProfile") == {"weight": "72.05", "ftp": "210", "height": "0"}

    def test_route_country_is_kept(self, sanitizer: ModuleType) -> None:
        """A route in the rider's country keeps its country."""
        page: EncodedValue = {
            "userProfile": {"countryIsoCode": "ZZ"},
            "route": {"countryCodeISO": "ZZ"},
        }

        payload = _sanitize(sanitizer, page)

        assert payload.find("countryIsoCode") == "NL"
        assert payload.find("countryCodeISO") == "ZZ"

    def test_deferred_profile_number_is_replaced(self, sanitizer: ModuleType) -> None:
        """A profile number that arrives on a later line is replaced there."""
        payload = _sanitize(sanitizer, {"userProfile": {"weight": Deferred(81.3)}})

        assert payload.find("weight") == 72.05

    def test_alias_of_profile_number_is_replaced(self, sanitizer: ModuleType) -> None:
        """A deferred alias does not keep the captured value."""
        text = '[{"_1":2},"weight",["P",2]]\nP2:[["Z","4"],81.3]\n'

        cleaned = sanitizer.FixtureSanitizer(text).sanitize()

        assert Payload.parse(cleaned).find("weight") == 72.05
        assert "81.3" not in cleaned

    def test_shared_deferred_value_is_not_changed_elsewhere(self, sanitizer: ModuleType) -> None:
        """Other users of a deferred value keep it."""
        shared = Deferred(75)

        payload = _sanitize(sanitizer, {"userProfile": {"weight": shared}, "boundary": shared})

        assert payload.find("weight") == 72
        assert payload.find("boundary") == 75

    def test_replaced_deferred_value_does_not_stay(self, sanitizer: ModuleType) -> None:
        """A deferred line that nothing refers to any more is left out."""
        text = TurboStreamEncoder().encode({"userProfile": {"weight": Deferred(81.3)}})

        assert "81.3" not in sanitizer.FixtureSanitizer(text).sanitize()

    def test_secret_container_may_contain_itself(self, sanitizer: ModuleType) -> None:
        """A container that leads back to itself is still redacted."""
        text = '[{"_1":2},"ENV",{"_3":4,"_5":6},"self",["P",9],"key","secret-value"]\nP9:2\n'

        assert "secret-value" not in sanitizer.FixtureSanitizer(text).sanitize()

    @pytest.mark.parametrize(
        "text",
        [
            '[{"_1":2},"birthDate","1931-05-06"]',
            '[{"_1":2},"birthDate",["Z",3],"1931-05-06"]',
            '[{"_1":2},"birthDate",["P",2]]\nP2:["1931-05-06"]\n',
        ],
        ids=["direct", "alias", "deferred"],
    )
    def test_birth_date_sent_as_text_is_replaced(self, sanitizer: ModuleType, text: str) -> None:
        """A birth date sent as text is replaced, however it is referenced."""
        cleaned = sanitizer.FixtureSanitizer(text).sanitize()

        assert Payload.parse(cleaned).find("birthDate") == "1990-01-01"
        assert "1931" not in cleaned

    def test_deferred_activity_list_is_replaced(self, sanitizer: ModuleType) -> None:
        """Activities in a deferred list are recognized without a start time."""
        page: EncodedValue = {"activities": Deferred([{"id": "ride-77", "title": "My Ride"}])}

        payload = _sanitize(sanitizer, page)

        assert payload.find("activities") == [{"id": "activity-1", "title": "Route 1"}]

    def test_notification_without_teaser_is_replaced(self, sanitizer: ModuleType) -> None:
        """Notification content is replaced when the optional fields are missing."""
        content: EncodedValue = {
            "message": "Well done, someone",
            "imageUrl": "https://images.test/1.jpg",
        }
        page: EncodedValue = {"items": [{"userImpression": None, "notificationCenter": content}]}

        payload = _sanitize(sanitizer, page)

        assert payload.find("notificationCenter") == {
            "message": "Message",
            "imageUrl": "https://example.invalid/media.jpg",
        }

    def test_references_written_as_text_are_followed(self, sanitizer: ModuleType) -> None:
        """A reference written as text still leads to its value after compaction."""
        text = '[{"_1":"2","_3":4},"name","Ada","weight",77]'

        payload = Payload.parse(sanitizer.FixtureSanitizer(text).sanitize())

        assert payload.find("name") == "Ada"
        assert payload.find("weight") == 72

    def test_typed_activity_dates_match_display_dates(self, sanitizer: ModuleType) -> None:
        """Each activity gets its own date, also when it is sent as a typed value."""
        start = datetime(2025, 3, 4, tzinfo=UTC)
        ride: dict[str, EncodedValue] = {"startUTC": start, "startDateDisplay": "Mar 4, 2025"}
        page: EncodedValue = {"activities": [{"id": "a", **ride}, {"id": "b", **ride}]}

        payload = _sanitize(sanitizer, page)

        activities = payload.find("activities")
        assert isinstance(activities, list)
        assert [
            (a["startUTC"], a["startDateDisplay"]) for a in activities if isinstance(a, dict)
        ] == [
            (datetime(2026, 1, 31, 10, tzinfo=UTC), "Jan 31, 2026, 10:00 AM UTC"),
            (datetime(2026, 1, 30, 10, tzinfo=UTC), "Jan 30, 2026, 10:00 AM UTC"),
        ]

    def test_sanitize_can_be_repeated(self, sanitizer: ModuleType) -> None:
        """Calling sanitize again on one instance gives the same result."""
        subject = sanitizer.FixtureSanitizer(TurboStreamEncoder().encode({"data": PROFILE}))

        assert subject.sanitize() == subject.sanitize()

    def test_captured_values_do_not_stay_in_the_text(self, sanitizer: ModuleType) -> None:
        """A replaced value is not left behind as an unused entry."""
        text = TurboStreamEncoder().encode({"userProfile": PROFILE})

        cleaned = sanitizer.FixtureSanitizer(text).sanitize()

        captured = [str(v) for v in PROFILE.values() if not isinstance(v, datetime)]
        assert [value for value in captured if value in cleaned] == []

    @pytest.mark.parametrize("fixture", sorted(FIXTURES_DIR.glob("*.txt")), ids=lambda p: p.name)
    def test_committed_fixture_is_sanitized(self, sanitizer: ModuleType, fixture: Path) -> None:
        """Sanitizing a committed fixture again changes nothing."""
        text = fixture.read_text(encoding="utf-8")

        assert sanitizer.FixtureSanitizer(text).sanitize() == text
