"""Tests for RouvyParser: unusual data, and pages read through the coda."""

from __future__ import annotations

from datetime import UTC, date, datetime

import pytest

from custom_components.rouvy.client import RouvyClient
from custom_components.rouvy.exceptions import RouvyResponseError
from custom_components.rouvy.fields import Fields
from custom_components.rouvy.parsers import RouvyParser
from tests.support.fake_rouvy import FakeRouvy
from tests.support.rouvy_payloads import CAPTURED, CAPTURED_EXTRA, EVENT_ID, RouvyPayloads


@pytest.fixture
def parser() -> RouvyParser:
    """A parser."""
    return RouvyParser()


class TestRealCaptures:
    """Values from sanitized real responses, read through the coda."""

    @pytest.fixture(autouse=True)
    def serve_captures(self, fake_rouvy: FakeRouvy, payloads: RouvyPayloads) -> None:
        """Make the fake portal answer with captures."""
        for endpoint in (*CAPTURED, *CAPTURED_EXTRA):
            fake_rouvy.state.bodies[endpoint] = payloads.captured(endpoint)

    async def test_user_profile(self, rouvy_client: RouvyClient) -> None:
        """The profile has identity, body metrics, and training settings."""
        profile = await rouvy_client.get_user_profile()

        assert profile.email == "rider@example.com"
        assert profile.username == "test-rider"
        assert profile.units == "METRIC"
        assert profile.weight_kg == 85.0
        assert profile.height_cm == 178.0
        assert profile.ftp_source == "ESTIMATED"
        assert profile.estimated_ftp_watts == 165
        assert profile.effective_ftp_watts == 165
        assert profile.max_heart_rate == 190
        assert profile.birth_date == date(1990, 1, 1)
        assert profile.account_privacy == "PUBLIC"

    async def test_training_zones(self, rouvy_client: RouvyClient) -> None:
        """Zones come from the zones page config."""
        zones = await rouvy_client.get_training_zones()

        assert zones.power_zones == (55, 75, 90, 105, 120, 150)
        assert zones.heart_rate_zones == (60, 65, 75, 82, 89, 94)
        assert zones.max_heart_rate == 190
        assert zones.estimated_ftp_watts == 165

    async def test_connected_apps(self, rouvy_client: RouvyClient) -> None:
        """Connected apps include active and available providers."""
        apps = await rouvy_client.get_connected_apps()

        assert len(apps) == 17
        assert sorted(a.provider_id for a in apps if a.is_active) == ["garminconnect", "strava"]

    async def test_profile_overview(self, rouvy_client: RouvyClient) -> None:
        """The overview has activities, totals, and career."""
        overview = await rouvy_client.get_profile_overview()

        assert len(overview.recent_activities) == 10
        assert overview.recent_activities[0].title == "Faistos | Crete"
        assert overview.recent_activities[0].started_at == datetime(
            2026, 2, 3, 0, 35, 7, tzinfo=UTC
        )
        assert overview.year_totals is not None
        assert overview.year_totals.distance_m == pytest.approx(89431.219)
        assert overview.month_totals is not None
        assert overview.career is not None
        assert (overview.career.experience_points, overview.career.level) == (1067, 5)

    async def test_challenges(self, rouvy_client: RouvyClient) -> None:
        """Available challenges parse with titles and start dates."""
        challenges = await rouvy_client.get_challenges()

        assert len(challenges) == 24
        assert all(c.title and c.starts_at for c in challenges)
        assert not any(c.is_active for c in challenges)

    async def test_events(self, rouvy_client: RouvyClient) -> None:
        """Joined, upcoming, and featured events are merged without duplicates."""
        events = await rouvy_client.get_events()

        assert len(events) == 20
        assert len({e.event_id for e in events}) == 20
        assert all(e.starts_at for e in events)
        assert not any(e.registered for e in events)
        assert events == sorted(
            events, key=lambda e: e.starts_at or datetime.max.replace(tzinfo=UTC)
        )

    async def test_favorite_routes(self, rouvy_client: RouvyClient) -> None:
        """The favourites collection lists the rider's favorite routes."""
        routes = await rouvy_client.get_favorite_routes()

        assert [r.route_id for r in routes] == [275570, 277442, 275576]
        assert all(r.favorite and r.distance_m > 0 for r in routes)

    async def test_achievements_and_trophies(self, rouvy_client: RouvyClient) -> None:
        """Achievement categories are counted; an account without trophies has none."""
        achievements = await rouvy_client.get_achievements()
        trophies = await rouvy_client.get_trophies()

        assert (achievements.total, achievements.earned) == (44, 0)
        assert trophies.total == 0

    async def test_weekly_stats_display_dates(self, rouvy_client: RouvyClient) -> None:
        """Display-format week bounds become inclusive Monday-to-Sunday dates."""
        weeks = await rouvy_client.get_weekly_activity_stats(2026, 10)

        assert [(w.week_start, w.week_end) for w in weeks[:2]] == [
            (date(2026, 9, 28), date(2026, 10, 4)),
            (date(2026, 10, 5), date(2026, 10, 11)),
        ]
        assert len(weeks) == 5
        assert weeks[1].contains(date(2026, 10, 11))
        assert not weeks[1].contains(date(2026, 10, 12))


class TestSyntheticPages:
    """Pages built with the encoder, read through the coda."""

    async def test_weekly_stats_sorted(self, rouvy_client: RouvyClient) -> None:
        """Weeks are sorted by start date."""
        weeks = await rouvy_client.get_weekly_activity_stats(2026, 10)

        assert [w.week_start for w in weeks] == [date(2026, 9, 28), date(2026, 10, 5)]
        assert weeks[1].ride.activity_count == 2
        assert weeks[1].contains(date(2026, 10, 10))

    async def test_challenges(self, rouvy_client: RouvyClient) -> None:
        """Challenges parse with registration state."""
        challenges = await rouvy_client.get_challenges()

        assert [c.is_active for c in challenges] == [True, False, False]
        assert challenges[1].is_done

    async def test_events_sorted(self, rouvy_client: RouvyClient) -> None:
        """Events from a deferred promise are sorted soonest first."""
        events = await rouvy_client.get_events()

        assert [e.event_id for e in events] == [EVENT_ID, "b2"]
        assert events[0].coins == 60
        assert events[0].experience == 200

    async def test_achievements_and_trophies(self, rouvy_client: RouvyClient) -> None:
        """Achievements and trophies are counted."""
        achievements = await rouvy_client.get_achievements()
        trophies = await rouvy_client.get_trophies()

        assert (achievements.total, achievements.earned) == (3, 2)
        assert (achievements.coins_earned, achievements.experience_earned) == (70, 140)
        assert trophies.total == 26

    async def test_friends_from_layout(self, rouvy_client: RouvyClient) -> None:
        """Friend counts come from the layout's deferred values."""
        friends = await rouvy_client.get_friends()

        assert (friends.total, friends.online) == (3, 1)


class TestEdgeCases:
    """Missing or unusual data."""

    def test_missing_profile_raises(self, parser: RouvyParser) -> None:
        """A page without userProfile is an error, since the profile is required."""
        with pytest.raises(RouvyResponseError, match="userProfile"):
            parser.user_profile(Fields({}))

    def test_profile_without_email(self, parser: RouvyParser) -> None:
        """An email-less profile parses with defaults."""
        profile = parser.user_profile(
            Fields({"userProfile": {"firebaseUid": "u1"}, "email": "nope"})
        )

        assert profile.user_id == "u1"
        assert profile.email is None
        assert profile.units == "METRIC"
        assert profile.display_name is None

    def test_zones_empty(self, parser: RouvyParser) -> None:
        """No zone data at all yields empty zones."""
        zones = parser.training_zones(Fields({}))

        assert zones.power_zones == ()
        assert zones.ftp_watts is None

    def test_zones_config_with_numbers(self, parser: RouvyParser) -> None:
        """Zone lists of plain numbers are accepted."""
        page = Fields({"config": {"power": {"value": 200, "zones": [50, 60]}}})

        zones = parser.training_zones(page)

        assert zones.power_zones == (50, 60)
        assert zones.heart_rate_zones == ()

    def test_connected_apps_skip_unnamed(self, parser: RouvyParser) -> None:
        """Providers without an id are skipped; missing names fall back to the id."""
        page = Fields({"activeProviders": [{"status": "active"}, {"providerId": "x"}]})

        apps = parser.connected_apps(page)

        assert [(a.provider_id, a.name, a.status) for a in apps] == [("x", "x", "unknown")]

    @pytest.mark.parametrize(
        ("career", "expected"),
        [
            pytest.param(
                {
                    "historyData": {"currentPoints": 100},
                    "careerLevels": [
                        {"sublevels": [{"points": 0}, {"points": 90}, {"points": 300}]}
                    ],
                },
                (100, 2),
                id="between-levels",
            ),
            pytest.param([], None, id="unexpected-type"),
            pytest.param({"careerLevels": []}, None, id="no-history"),
        ],
    )
    def test_career_shapes(
        self, parser: RouvyParser, career: object, expected: tuple[int, int] | None
    ) -> None:
        """The level counts the thresholds the points have reached."""
        overview = parser.profile_overview(Fields({"careerData": career}))

        result = overview.career
        assert (None if result is None else (result.experience_points, result.level)) == expected

    @pytest.mark.parametrize(
        ("page", "expected"),
        [
            pytest.param(
                {"friendsPromise": {"total": 7}, "onlineFriendsCount": 2}, (7, 2), id="both"
            ),
            pytest.param({"friendsPromise": {"total": 7}}, (7, 0), id="total-only"),
            pytest.param({"onlineFriendsCount": 2}, (0, 2), id="online-only"),
            pytest.param({}, (0, 0), id="absent"),
        ],
    )
    def test_friends(
        self, parser: RouvyParser, page: dict[str, object], expected: tuple[int, int]
    ) -> None:
        """Friend counts come from the signed-in account."""
        friends = parser.friends(Fields(page))

        assert (friends.total, friends.online) == expected

    def test_trophies_without_a_total(self, parser: RouvyParser) -> None:
        """Without a total, the listed trophies are counted."""
        page = Fields({"trophiesData": {"trophies": [{"type": "GOLD"}, {"type": "SILVER"}]}})

        assert parser.trophies(page).total == 2

    def test_events_with_missing_start(self, parser: RouvyParser) -> None:
        """Events without a start time sort last and fall back to top-level fields."""
        page = Fields(
            {
                "upcomingEventsPromise": [
                    {"id": "no-start", "title": "TBD", "experience": 5},
                    {"id": "early", "startDateTime": "2026-10-11T08:00:00Z"},
                ]
            }
        )

        events = parser.events(page)

        assert [e.event_id for e in events] == ["early", "no-start"]
        assert events[1].experience == 5

    def test_period_totals_absent(self, parser: RouvyParser) -> None:
        """Missing statistics give no period totals."""
        overview = parser.profile_overview(Fields({"statisticsPromise": {"yearly": []}}))

        assert overview.year_totals is not None
        assert overview.year_totals.distance_m == 0.0
        assert overview.month_totals is None

    def test_empty_collections(self, parser: RouvyParser) -> None:
        """Pages without the expected keys yield empty results."""
        page = Fields({})

        assert parser.challenges(page) == []
        assert parser.favorite_routes(page) == []
        assert parser.events(page) == []
        assert parser.weekly_activity_stats(page) == []
        assert parser.achievements(page).total == 0
        assert parser.trophies(page).total == 0
        assert parser.friends(page).total == 0

    def test_weekly_stats_missing_types(self, parser: RouvyParser) -> None:
        """Weeks with missing type totals or dates still parse."""
        page = Fields({"0": {"activityTypeStats": {"ride": {"distM": 1000}}}})

        weeks = parser.weekly_activity_stats(page)

        assert weeks[0].ride.distance_m == 1000
        assert weeks[0].workout.distance_m == 0
        assert not weeks[0].contains(date(2026, 1, 1))
