"""Async GET policy and process-local resources for one stdio server."""
import asyncio
from contextlib import AsyncExitStack, asynccontextmanager
from contextvars import ContextVar
from copy import deepcopy
from time import monotonic

import httpx


class Session:
    def __init__(self, stack: AsyncExitStack):
        self.stack = stack
        self.client = None
        self.lock = asyncio.Lock()
        self._weather = {}

    async def connection(self):
        async with self.lock:
            if self.client is None:
                self.client = await self.stack.enter_async_context(httpx.AsyncClient())
            return self.client

    async def current(self, lat, lng, fetch):
        key = (lat, lng)
        now = monotonic()
        for old in [k for k, (expires, _) in self._weather.items() if expires <= now]:
            del self._weather[old]
        if key in self._weather:
            return deepcopy(self._weather[key][1])
        result = await fetch(lat, lng)
        if len(self._weather) >= 64 and key not in self._weather:
            del self._weather[next(iter(self._weather))]
        self._weather[key] = (monotonic() + 60, deepcopy(result))
        return result


session: ContextVar[Session | None] = ContextVar("provider_session", default=None)


@asynccontextmanager
async def lifespan(server):
    async with AsyncExitStack() as stack:
        token = session.set(Session(stack))
        try:
            yield {}
        finally:
            session.reset(token)


async def _request(client, url, timeout, options):
    for attempt in range(2):
        try:
            response = await client.get(url, timeout=timeout / 2, **options)
        except (httpx.ConnectError, httpx.ConnectTimeout, httpx.ReadTimeout):
            if attempt:
                raise
        else:
            if (attempt or response.status_code not in (502, 503, 504)
                    or "retry-after" in response.headers):
                return response
        await asyncio.sleep(0.2)


async def get(url, *, timeout, **options):
    """Bound the whole operation, including backoff. Propagate caller cancellation."""
    try:
        async with asyncio.timeout(timeout):
            active = session.get()
            if active is not None:
                return await _request(await active.connection(), url, timeout, options)
            async with httpx.AsyncClient() as client:
                return await _request(client, url, timeout, options)
    except (ImportError, httpx.InvalidURL) as exc:
        raise httpx.RequestError("Invalid HTTP configuration") from exc
    except TimeoutError as exc:
        raise httpx.TimeoutException("Provider deadline exceeded") from exc
