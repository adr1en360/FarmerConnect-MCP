"""Offline tests of the real async HTTP path with synthetic responses."""
import asyncio
import unittest
from unittest.mock import patch

import httpx
from mcp.shared.memory import create_connected_server_and_client_session

from farmerconnect_mcp import server, transport


def client_for(handler):
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler), trust_env=False)
    return patch.object(transport.httpx, "AsyncClient", return_value=client)


class TransportTests(unittest.IsolatedAsyncioTestCase):
    async def test_retry_budget(self):
        for status, headers, attempts in [
            (503, {}, 2), (429, {}, 1), (503, {"Retry-After": "60"}, 1), (400, {}, 1)
        ]:
            calls = []

            def respond(request):
                calls.append(request)
                return httpx.Response(status, headers=headers)

            with client_for(respond):
                result = await transport.get("https://example.org", timeout=2)
                self.assertEqual(result.status_code, status)
                self.assertEqual(len(calls), attempts)

    async def test_concurrency_and_deadline(self):
        started = asyncio.Event()
        release = asyncio.Event()

        async def respond(request):
            if request.url.path == "/slow":
                started.set()
                await release.wait()
            return httpx.Response(200)

        with client_for(respond):
            async with transport.lifespan(None):
                slow = asyncio.create_task(transport.get("https://example.org/slow", timeout=2))
                await asyncio.wait_for(started.wait(), 1)
                try:
                    fast = await transport.get("https://example.org/fast", timeout=1)
                    self.assertEqual(fast.status_code, 200)
                    self.assertFalse(slow.done())
                    with self.assertRaises(httpx.TimeoutException):
                        await transport.get("https://example.org/slow", timeout=0.05)
                finally:
                    release.set()
                    await slow

    async def test_cache_through_mcp(self):
        calls = []

        def respond(request):
            calls.append(request)
            if len(calls) == 1:
                raise httpx.ConnectError("temporary")
            if len(calls) == 2:
                return httpx.Response(200, json={})
            return httpx.Response(200, json={
                "current": {"temperature_2m": len(calls), "interval": 900, "precipitation": 0},
                "current_units": {"temperature_2m": "°C", "precipitation": "mm"},
            })

        with client_for(respond) as factory, patch.object(transport, "monotonic", return_value=0) as clock:
            async with create_connected_server_and_client_session(server.mcp) as client:
                async def current(lat):
                    reply = await client.call_tool("get_weather_now", {"lat": lat, "lng": 3})
                    return reply.structuredContent["result"]

                self.assertIn("error", await current(6))
                self.assertEqual(len(calls), 2)
                good = await current(6)
                self.assertEqual(good["current"]["temperature_2m"], 3)
                clock.return_value = 59
                self.assertEqual(await current(6), good)
                self.assertNotEqual(await current(7), good)
                clock.return_value = 60
                self.assertNotEqual(await current(6), good)
                self.assertEqual(len(calls), 5)
            factory.assert_called_once()
            self.assertTrue(factory.return_value.is_closed)
