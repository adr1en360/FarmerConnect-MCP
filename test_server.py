import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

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
    @patch("farmerconnect_mcp.transport.get", return_value=MagicMock(), side_effect=httpx.ReadTimeout("key=test-secret"))
    def test_geocoder_timeout(self, get):
        for result in (main.forward_geocode("Lagos"), main.reverse_geocode(6, 3)):
            self.assertIn("error", result)
            self.assertNotIn("test-secret", str(result))
        self.assertEqual(get.call_args.kwargs["timeout"], 10)

    @patch.object(main, "LOCATIONIQ_API_KEY", None)
    @patch("farmerconnect_mcp.transport.get", return_value=MagicMock())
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

    @patch("farmerconnect_mcp.transport.get", return_value=MagicMock())
    def test_forecast_contract(self, get):
        dates = ["2026-12-31", "2027-01-01"]
        payload = {
            "timezone": "Africa/Lagos",
            "daily_units": {"precipitation_sum": "mm"},
            "daily": {"time": dates, "precipitation_sum": [0, 2], "weathercode": [0, 3]},
        }
        get.return_value.json.return_value = payload
        self.assertEqual(main.get_weather_forecast(6, 3, 2), payload)
        params = get.call_args.kwargs["params"]
        self.assertEqual((params["forecast_days"], params["timezone"]), (2, "auto"))
        for times, rain in [
            (dates[:1], [0, 1]), (dates, [0]), (dates, [0, 1, 2]),
            ([dates[0], dates[0]], [0, 1]), (dates[::-1], [0, 1]),
            ([dates[0], "2027-01-02"], [0, 1]), (["bad", dates[1]], [0, 1]),
        ]:
            with self.subTest(times=times, rain=rain):
                payload["daily"] = {"time": times, "precipitation_sum": rain}
                self.assertIn("error", main.get_weather_forecast(6, 3, 2))

    @patch("farmerconnect_mcp.transport.get", return_value=MagicMock())
    def test_precipitation_validation(self, get):
        for value in (None, True, "0", -1, float("nan"), float("inf")):
            with self.subTest(value=value):
                get.return_value.json.return_value = {
                    "daily_units": {"precipitation_sum": "mm"},
                    "daily": {"time": ["2026-12-25"], "precipitation_sum": [value]},
                    "current_units": {"temperature_2m": "°C", "precipitation": "mm"},
                    "current": {"temperature_2m": 25, "precipitation": value, "interval": 900},
                }
                self.assertIn("error", main.get_weather_forecast(6, 3, 1))
                self.assertIn("error", main.get_weather_now(6, 3))

    @patch("farmerconnect_mcp.transport.get", return_value=MagicMock())
    def test_current_compatibility(self, get):
        get.return_value.json.return_value = {
            "current": {"temperature_2m": 27, "precipitation": 0, "interval": 900, "wind_speed_10m": 4},
            "current_units": {"temperature_2m": "°C", "precipitation": "mm", "wind_speed_10m": "km/h"},
        }
        result = main.get_weather_now(6, 3)
        self.assertEqual(result["current_weather"]["temperature"], 27)
        self.assertEqual(result["current_weather"]["windspeed"], 4)
        self.assertEqual(result["current_weather_units"]["windspeed"], "km/h")
        get.return_value.json.return_value["current_units"]["precipitation"] = "inch"
        self.assertIn("error", main.get_weather_now(6, 3))

    @patch("farmerconnect_mcp.transport.get", return_value=MagicMock(), side_effect=httpx.ReadTimeout("private"))
    def test_weather_timeout(self, get):
        for result in (main.get_weather_now(6, 3), main.get_weather_forecast(6, 3)):
            self.assertIn("error", result)
            self.assertNotIn("private", str(result))
        self.assertEqual(get.call_args.kwargs["params"]["forecast_days"], 7)

    @patch("farmerconnect_mcp.transport.get", return_value=MagicMock())
    def test_invalid_geocoding_coordinates(self, get):
        for value in (True, False, float("nan"), float("inf"), 91, -91):
            for key in (None, "fixture"):
                with self.subTest(value=value, keyed=bool(key)), patch.object(main, "LOCATIONIQ_API_KEY", key):
                    get.return_value.json.return_value = (
                        [dict(display_name="Test", lat=value, lon="0")] if key else
                        {"results": [dict(name="Test", latitude=value, longitude=0)]}
                    )
                    self.assertIn("error", main.forward_geocode("Test"))

    @patch.object(main, "LOCATIONIQ_API_KEY", "fixture")
    @patch("farmerconnect_mcp.transport.get", return_value=MagicMock())
    def test_locationiq_labels_and_filter(self, get):
        for label in ("  ", True, ["Test"]):
            get.return_value.json.return_value = {"display_name": label}
            self.assertIn("error", main.reverse_geocode(0, 0))
        get.return_value.json.return_value = [dict(display_name=" Test ", lat="0", lon="0")]
        result = main.forward_geocode("Test", "NG")
        self.assertEqual(get.call_args.kwargs["params"]["countrycodes"], "ng")
        self.assertEqual(result, dict(place_name="Test", source="LocationIQ",
                                      lat=0, lng=0, formatted_address="Test"))

    @patch("farmerconnect_mcp.transport.get", return_value=MagicMock())
    def test_local_crop_privacy(self, get):
        import json
        from farmerconnect_mcp.crops import CropUnavailable, LocalCrops

        for name in (" ", "Rice|Wheat", "Rice\x1fWheat"):
            self.assertIn("error", main.get_crop_info(name, "private"))
        for name, record in json.loads(main.CROP_DB.read_text(encoding="utf-8")).items():
            self.assertEqual(main.get_crop_info(name.upper(), "private"), record)
        with tempfile.TemporaryDirectory() as cwd:
            path = Path(cwd) / "bad.json"
            path.write_text('{"rice": {}}')
            with self.assertRaises(CropUnavailable):
                import asyncio
                asyncio.run(LocalCrops(path).lookup("rice"))
        get.assert_not_called()

    @patch("farmerconnect_mcp.transport.get", return_value=MagicMock())
    def test_wikipedia_contract(self, get):
        url = "https://en.wikipedia.org/wiki/Rice"
        page = dict(title="Rice", extract="A cereal.", fullurl=url)
        for pages in (
            {}, {"-1": {"missing": ""}}, {"1": page, "2": page},
            {"1": dict(page, extract=" ")}, {"1": dict(page, fullurl="https://example.org/")},
            {"1": dict(page, pageprops={"disambiguation": ""})},
        ):
            with self.subTest(pages=pages):
                get.return_value.json.return_value = {"query": {"pages": pages}}
                self.assertIn("error", main.get_crop_info("Rice", "private"))
        get.return_value.json.return_value = {"query": {"pages": {"1": page}}}
        self.assertEqual(main.get_crop_info(" Rice ", "private"), {
            "source": "Wikipedia", "crop_name": "Rice", "summary": "A cereal.", "url": url,
        })
        self.assertNotIn("private", str(get.call_args_list))
        get.side_effect = httpx.ReadTimeout("internal detail")
        self.assertNotIn("internal detail", main.get_crop_info("Rice", "private")["error"])
