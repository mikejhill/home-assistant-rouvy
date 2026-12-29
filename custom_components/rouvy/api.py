"""Construction of Rouvy clients for Home Assistant."""

from __future__ import annotations

from collections.abc import Callable
from typing import ClassVar

from codapact.core.net import SafeHttpClient
from codapact.runtime import StaticAuth
from codapact_rouvy import Client
from codapact_rouvy._account import ORIGIN, SCHEME, AccountLogin, Signer
from homeassistant.core import HomeAssistant

from custom_components.rouvy.client import RouvyClient


class RouvyClientFactory:
    """Create Rouvy clients.

    ``signer`` is where Rouvy's remedy for its firewall goes: it receives every request,
    sign-in included, and returns it with the headers or signature Rouvy asked for.
    Tests replace the other settings to target a fake portal.
    """

    signer: ClassVar[Signer | None] = None
    origin: ClassVar[str] = ORIGIN
    allow_http: ClassVar[bool] = False
    timeout_s: ClassVar[float] = 30.0

    @classmethod
    async def create(cls, hass: HomeAssistant, email: str, password: str) -> RouvyClient:
        """Return a client with its own Rouvy session."""
        # Loading the coda's model reads files, so it happens outside the event loop
        coda, account = await hass.async_add_executor_job(cls.build, email, password)

        async def run[T](target: Callable[[], T], /) -> T:
            return await hass.async_add_executor_job(target)

        return RouvyClient(coda, account, run)

    @classmethod
    def build(cls, email: str, password: str) -> tuple[Client, AccountLogin]:
        """Assemble the coda's client and sign-in; blocks while it reads files."""
        http = SafeHttpClient(allow_private=cls.allow_http, timeout=cls.timeout_s)
        account = AccountLogin(email, password, http, signer=cls.signer, origin=cls.origin)
        coda = Client(
            base_url=cls.origin,
            transport=http,
            auth=StaticAuth({SCHEME: account}),
            # Rouvy changes fields without notice; the parsers accept whatever is usable
            response_validation="off",
        )
        return coda, account
