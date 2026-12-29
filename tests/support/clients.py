"""Rouvy clients that run without Home Assistant."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from types import TracebackType
from typing import Self

from custom_components.rouvy.api import RouvyClientFactory
from custom_components.rouvy.client import RouvyClient
from tests.support.fake_rouvy import VALID_EMAIL, VALID_PASSWORD


class Clients:
    """Creates clients from the integration's factory, with their own worker threads."""

    def __init__(self) -> None:
        self._executor = ThreadPoolExecutor(8, thread_name_prefix="asyncio_rouvy")

    def __enter__(self) -> Self:
        """Return self."""
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        """Wait for the worker threads to end."""
        self._executor.shutdown()

    def create(self, email: str = VALID_EMAIL, password: str = VALID_PASSWORD) -> RouvyClient:
        """Return a client with its own session."""
        return RouvyClient(*RouvyClientFactory.build(email, password), self._run)

    async def _run[T](self, target: Callable[[], T], /) -> T:
        """Run blocking work in a worker thread."""
        return await asyncio.get_running_loop().run_in_executor(self._executor, target)
