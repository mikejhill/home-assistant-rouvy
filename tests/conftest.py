"""Fixtures shared by every test layer."""

from __future__ import annotations

from collections.abc import AsyncGenerator, Iterator
from datetime import date

import pytest
from aiohttp.test_utils import TestServer

from custom_components.rouvy.api import RouvyClientFactory
from custom_components.rouvy.client import RouvyClient
from tests.support.clients import Clients
from tests.support.fake_rouvy import FakeRouvy
from tests.support.rouvy_payloads import RouvyPayloads


@pytest.fixture
def payloads() -> RouvyPayloads:
    """Response bodies anchored to a fixed 'today'."""
    return RouvyPayloads(today=date(2026, 10, 10))


@pytest.fixture
def fake_rouvy(payloads: RouvyPayloads) -> FakeRouvy:
    """A fake riders portal with default fixtures."""
    return FakeRouvy(payloads)


@pytest.fixture
async def fake_rouvy_server(
    fake_rouvy: FakeRouvy,
    socket_enabled: None,
) -> AsyncGenerator[TestServer]:
    """The fake portal listening on a loopback port.

    The HA test plugin blocks socket creation; ``socket_enabled`` lifts that while its
    host allow-list still limits connections to loopback.
    """
    del socket_enabled
    server = TestServer(fake_rouvy.build_app(), host="127.0.0.1")
    await server.start_server(access_log=None)
    yield server
    await server.close()


@pytest.fixture
def portal(fake_rouvy_server: TestServer) -> Iterator[None]:
    """Point the integration's client factory at the fake portal."""
    with pytest.MonkeyPatch.context() as monkeypatch:
        monkeypatch.setattr(
            RouvyClientFactory, "origin", str(fake_rouvy_server.make_url("/")).rstrip("/")
        )
        monkeypatch.setattr(RouvyClientFactory, "allow_http", True)
        monkeypatch.setattr(RouvyClientFactory, "timeout_s", 5.0)
        yield


@pytest.fixture
def clients(portal: None) -> Iterator[Clients]:
    """Creates clients connected to the fake portal."""
    del portal
    with Clients() as clients:
        yield clients


@pytest.fixture
def rouvy_client(clients: Clients) -> RouvyClient:
    """A client connected to the fake portal."""
    return clients.create()
