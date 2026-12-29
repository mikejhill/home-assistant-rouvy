"""Fixtures for authenticated, read-only smoke tests against the real Rouvy API.

Rouvy throttles repeated logins (HTTP 429 after a few in quick succession), so the
whole module shares one signed-in client.
"""

from __future__ import annotations

import os
from collections.abc import AsyncGenerator, Iterator
from pathlib import Path

import pytest
import pytest_asyncio
from dotenv import load_dotenv

from custom_components.rouvy.client import RouvyClient
from custom_components.rouvy.exceptions import RouvyBlockedError
from tests.support.clients import Clients
from tests.support.network import RealNetwork


@pytest.fixture(scope="module", autouse=True)
def real_network() -> Iterator[None]:
    """Allow real outbound connections for the whole module."""
    with pytest.MonkeyPatch.context() as monkeypatch:
        RealNetwork.enable(monkeypatch)
        yield


@pytest.fixture(scope="module")
def live_credentials() -> tuple[str, str]:
    """Credentials from ROUVY_TEST_EMAIL / ROUVY_TEST_PASSWORD (environment or .env), or skip."""
    load_dotenv(Path(__file__).resolve().parents[2] / ".env", override=False)
    email = os.environ.get("ROUVY_TEST_EMAIL", "")
    password = os.environ.get("ROUVY_TEST_PASSWORD", "")
    if not email or not password:
        pytest.skip("Set ROUVY_TEST_EMAIL and ROUVY_TEST_PASSWORD to run live tests")
    return email, password


@pytest_asyncio.fixture(scope="module", loop_scope="module")
async def live_client(
    real_network: None, live_credentials: tuple[str, str]
) -> AsyncGenerator[RouvyClient]:
    """One signed-in client for the test account, shared by the module."""
    del real_network
    with Clients() as clients:
        client = clients.create(*live_credentials)
        try:
            await client.validate_credentials()
        except RouvyBlockedError:
            pytest.skip("Rouvy's firewall refuses programs")
        yield client
