import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from farmerconnect_mcp import server as main


class ServerTests(unittest.IsolatedAsyncioTestCase):
    async def test_stdio_from_another_directory(self):
        with tempfile.TemporaryDirectory() as cwd:
            server = StdioServerParameters(
                command=sys.executable, args=[str(Path(__file__).resolve().with_name("main.py"))], cwd=cwd
            )
            async with stdio_client(server) as streams, ClientSession(*streams) as client:
                await client.initialize()
                tools = {tool.name for tool in (await client.list_tools()).tools}
                self.assertTrue({"get_crop_info", "get_weather_forecast"} <= tools)
                prompts = {p.name for p in (await client.list_prompts()).prompts}
                self.assertIn("watering_advice", prompts)
                result = await client.call_tool(
                    "get_crop_info", {"crop_name": " Maize ", "location": "Nigeria"}
                )
                self.assertFalse(result.isError)
                self.assertIn("planting", result.structuredContent["result"])

    @patch.object(main, "LOCATIONIQ_API_KEY", "test-secret")
    @patch("farmerconnect_mcp.server.httpx.get", side_effect=httpx.ReadTimeout("key=test-secret"))
    def test_geocoder_timeout(self, get):
        for result in (main.forward_geocode("Lagos"), main.reverse_geocode(6, 3)):
            self.assertIn("error", result)
            self.assertNotIn("test-secret", str(result))
        self.assertEqual(get.call_args.kwargs["timeout"], 10)

    @patch.object(main, "LOCATIONIQ_API_KEY", None)
    @patch("farmerconnect_mcp.server.httpx.get")
    def test_local_errors(self, get):
        self.assertIn("error", main.reverse_geocode(6, 3))
        for days in (0, 17):
            self.assertIn("error", main.get_weather_forecast(6, 3, days))
        get.assert_not_called()

    def test_land_area(self):
        result = main.calculate_agro_metric(
            "land_area", {"length": 20, "width": 30, "unit": "meters"}
        )
        self.assertEqual(result, {"area": 600, "unit": "square meters"})

    @patch("farmerconnect_mcp.server.httpx.get")
    def test_weather(self, get):
        get.return_value.json.return_value = {"daily": {"precipitation_sum": [2]}}
        result = main.get_weather_forecast(6, 3, 1)
        self.assertEqual(result["daily"]["precipitation_sum"], [2])
        self.assertEqual(get.call_args.kwargs["params"]["forecast_days"], 1)
