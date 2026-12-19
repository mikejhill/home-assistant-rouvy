"""Canary test that detects upstream changes to Rouvy's sign-in.

It uses no account: bogus credentials exercise the same path as a real sign-in. The
coda's own tests cover the rest of the website's contract. Run locally with
``uv run poe contract``.
"""

from __future__ import annotations

import pytest

from custom_components.rouvy.exceptions import RouvyBlockedError, RouvyInvalidCredentialsError
from tests.support.clients import Clients


@pytest.mark.contract
@pytest.mark.xfail(
    raises=RouvyBlockedError, reason="Rouvy's firewall refuses programs", strict=False
)
async def test_bogus_credentials_are_rejected_as_invalid() -> None:
    """Rouvy answers a wrong password with the form error the integration recognises."""
    with Clients() as clients:
        client = clients.create("contract-test@example.invalid", "definitely-not-the-password")
        with pytest.raises(RouvyInvalidCredentialsError):
            await client.validate_credentials()
