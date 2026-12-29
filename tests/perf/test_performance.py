"""Performance budgets and benchmarks for parsing and fetching."""

from __future__ import annotations

import asyncio
import time

import pytest
from pytest_benchmark.fixture import BenchmarkFixture

from custom_components.rouvy.client import RouvyClient
from custom_components.rouvy.fields import Fields
from custom_components.rouvy.parsers import RouvyParser
from tests.support.fake_rouvy import FakeRouvy

pytestmark = pytest.mark.perf


@pytest.fixture(scope="module")
def large_overview() -> Fields:
    """A profile overview with 2,500 activities."""
    return Fields(
        {
            "activities": [
                {
                    "id": f"activity-{i}",
                    "title": f"Route {i % 400}",
                    "startUTC": f"2026-01-{i % 28 + 1:02d}T07:00:00.000Z",
                    "training": "ROUTE",
                    "total": {"distM": 1000.5 * i, "elevM": i % 900, "movingTimeSec": 60 * i},
                    "trainingScore": i % 120,
                }
                for i in range(2500)
            ]
        }
    )


class TestBudgets:
    """Hard limits that fail CI on regressions."""

    async def test_reads_run_concurrently(
        self, rouvy_client: RouvyClient, fake_rouvy: FakeRouvy
    ) -> None:
        """Eight reads with 200 ms latency each finish in about one round trip, not eight."""
        await rouvy_client.validate_credentials()
        fake_rouvy.state.latency_s = 0.2

        started = time.perf_counter()
        await asyncio.gather(
            rouvy_client.get_user_profile(),
            rouvy_client.get_training_zones(),
            rouvy_client.get_connected_apps(),
            rouvy_client.get_profile_overview(),
            rouvy_client.get_challenges(),
            rouvy_client.get_events(),
            rouvy_client.get_achievements(),
            rouvy_client.get_trophies(),
        )
        elapsed = time.perf_counter() - started

        assert elapsed < 1.0, f"8 reads took {elapsed:.3f}s"

    def test_parse_large_activity_list(self, large_overview: Fields) -> None:
        """Parsing 2,500 activities takes under half a second."""
        started = time.perf_counter()
        overview = RouvyParser().profile_overview(large_overview)
        elapsed = time.perf_counter() - started

        assert len(overview.recent_activities) == 2500
        assert elapsed < 0.5, f"parse took {elapsed:.3f}s"


class TestBenchmarks:
    """Benchmarks recorded in CI (pytest-benchmark)."""

    def test_parse_overview(self, benchmark: BenchmarkFixture, large_overview: Fields) -> None:
        """Parse the large profile overview."""
        parser = RouvyParser()

        overview = benchmark(lambda: parser.profile_overview(large_overview))

        assert len(overview.recent_activities) == 2500
