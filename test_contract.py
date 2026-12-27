"""Exercise the public MCP interface with deterministic provider fixtures."""
import unittest
from unittest.mock import MagicMock, patch

from mcp.shared.memory import create_connected_server_and_client_session

from farmerconnect_mcp import server as main


class Contract(unittest.IsolatedAsyncioTestCase):
    async def test_prompts(self):
        values = dict(place_name="Ikorodu", crop_name="maize", length="20", width="30",
                      unit="meters", plant_count="10", area="2", area_unit="hectare",
                      avg_yield_per_unit="40", value_kg="1", value_meters="2",
                      time_str="2026-01-01T00:00:00", from_timezone="UTC", to_timezone="Africa/Lagos")
        async with create_connected_server_and_client_session(main.mcp) as client:
            prompts = (await client.list_prompts()).prompts
            self.assertEqual(len(prompts), 8)
            rendered = {}
            for p in prompts:
                args = {a.name: values[a.name] for a in p.arguments}
                reply = await client.get_prompt(p.name, args)
                rendered[p.name] = reply.messages[0].content.text
                self.assertIn("tool", rendered[p.name])
            self.assertIn("location", rendered["watering_advice"])
            self.assertIn("current.precipitation", rendered["get_weather"])

    @patch.object(main, "LOCATIONIQ_API_KEY", "fixture")
    @patch("farmerconnect_mcp.transport.get", return_value=MagicMock())
    async def test_tools(self, get):
        async with create_connected_server_and_client_session(main.mcp) as client:
            seen = set()

            async def call(name, **args):
                seen.add(name)
                reply = await client.call_tool(name, args)
                self.assertFalse(reply.isError, reply.content)
                return reply.structuredContent["result"]

            triangle = [[0, 0], [0.001, 0], [0, 0.001], [0, 0]]
            field = await call("measure_field", geometry={"type": "Polygon", "coordinates": [triangle]})
            self.assertAlmostEqual(field["area_m2"], 6154.54, delta=0.01)
            missing = await call("assess_planting_window", forecast={}, criteria={})
            self.assertEqual(missing["status"], "insufficient_evidence")
            missing = await call("assess_weather_risks", forecast={}, limits={})
            self.assertEqual(missing["status"], "insufficient_evidence")
            invalid = await call("simulate_farm_budget", budget={})
            self.assertIn("error", invalid)
            missing = await call("estimate_crop_water_demand", forecast={}, assumptions={})
            self.assertEqual(missing["status"], "insufficient_evidence")
            get.assert_not_called()

            for crop in ("maize", "cassava", "sorghum", "yams", "millet"):
                self.assertIn("planting", await call("get_crop_info", crop_name=crop, location="NG"))
            self.assertEqual((await call("get_current_datetime"))["timezone"], "UTC")
            self.assertEqual((await call("relative_time", days=1))["offset_used"]["days"], 1)
            self.assertEqual((await call("get_timestamp", time_str="1970-01-01T00:00:00Z"))["timestamp"], 0)
            local = await call("convert_time", time_str="2026-01-01T23:00:00",
                               from_timezone="UTC", to_timezone="Africa/Lagos")
            self.assertEqual(local["converted_time"], "2026-01-02T00:00:00+01:00")
            for op, args, key, expected in [
                ("land_area", dict(length=20, width=30, unit="meters"), "area", 600),
                ("plant_density", dict(plant_count=10, area=2, area_unit="hectare"), "density", 5),
                ("yield_estimate", dict(area=2, avg_yield_per_unit=40), "estimated_yield", 80),
                ("convert_length", dict(value=1, from_unit="meters", to_unit="feet"), "value", 3.28084),
                ("convert_weight", dict(value=1, from_unit="kg", to_unit="lbs"), "value", 2.20462),
            ]:
                result = await call("calculate_agro_metric", calculation_type=op, inputs=args)
                self.assertAlmostEqual(result[key], expected)
                if op == "plant_density":
                    self.assertEqual(result["unit"], "plants per hectare")
            place = dict(display_name="Ikorodu", lat="6.6", lon="3.5")
            get.return_value.json.return_value = [dict(place, lon=False)]
            self.assertIn("error", await call("forward_geocode", place_name="Ikorodu"))
            get.return_value.json.return_value = [place]
            self.assertEqual((await call("forward_geocode", place_name="Ikorodu"))["lng"], 3.5)
            coords = dict(lat=6.6, lng=3.5)
            get.return_value.json.return_value = place
            self.assertEqual((await call("reverse_geocode", **coords))["formatted_address"], "Ikorodu")
            get.return_value.json.return_value = {
                "current": {"temperature_2m": 27, "precipitation": 0, "interval": 900},
                "current_units": {"temperature_2m": "°C", "precipitation": "mm"},
            }
            self.assertEqual((await call("get_weather_now", **coords))["current"]["precipitation"], 0)
            self.assertIn("precipitation", get.call_args.kwargs["params"]["current"])
            payload = {
                "daily_units": {"precipitation_sum": "mm"},
                "daily": {"time": ["2026-12-25"], "precipitation_sum": [None]},
            }
            get.return_value.json.return_value = payload
            self.assertIn("error", await call("get_weather_forecast", days=1, **coords))
            payload["daily"]["precipitation_sum"] = [2]
            self.assertIn("daily", await call("get_weather_forecast", days=1, **coords))
            args = dict(**coords, start_date="2024-02-29", end_date="2024-02-29")
            payload.update(timezone="Africa/Lagos")
            payload["daily_units"].update(temperature_2m_min="°C", temperature_2m_max="°C")
            daily = dict(time=["2024-02-29"], precipitation_sum=[0],
                         temperature_2m_min=[20], temperature_2m_max=[30])
            for invalid in (dict(time=["2024-03-01"]), dict(precipitation_sum=[None]),
                            dict(precipitation_sum=[-1]), dict(temperature_2m_max=[]),
                            dict(temperature_2m_min=[31]), dict(temperature_2m_max=[True])):
                payload["daily"] = dict(daily, **invalid)
                self.assertIn("error", await call("get_historical_weather", **args))
            payload["daily"] = daily
            payload["daily_units"]["precipitation_sum"] = "inch"
            self.assertIn("error", await call("get_historical_weather", **args))
            payload["daily_units"]["precipitation_sum"] = "mm"
            result = await call("get_historical_weather", **args)
            self.assertEqual(result["daily"], daily)
            self.assertEqual(result["model"], "ECMWF ERA5 reanalysis")
            self.assertEqual(get.call_args.kwargs["params"]["models"], "era5")
            self.assertEqual(get.call_args.args[0], "https://archive-api.open-meteo.com/v1/archive")
            self.assertEqual(seen, {t.name for t in (await client.list_tools()).tools})

    def test_standard_crop_demand(self):
        from datetime import UTC, datetime
        today = datetime.now(UTC).date().isoformat()
        key = "et0_fao_evapotranspiration"
        daily = dict(time=[today], precipitation_sum=[0], temperature_2m_min=[10],
                     temperature_2m_max=[20], et0_fao_evapotranspiration=[4])
        units = dict(precipitation_sum="mm", temperature_2m_min="°C",
                     temperature_2m_max="°C", et0_fao_evapotranspiration="mm")
        sample = dict(timezone="UTC", daily=daily, daily_units=units)
        inputs = dict(crop="Test", stage="Fixture", kc_source="Test only", kc=1.25, area_ha=0.5)
        estimate = main.estimate_crop_water_demand
        self.assertEqual(estimate(sample, inputs)["totals"],
                         dict(et0_mm=4, precipitation_mm=0, etc_mm=5, etc_m3=25))
        for change in (dict(kc=True), dict(kc=-1), dict(kc=float("inf")), dict(area_ha=0),
                       dict(stage=" "), dict(kc_source=""), dict(crop=""), dict(extra=1)):
            self.assertIn("error", estimate(sample, dict(inputs, **change)))
        for values in ([], [None], [-1], [True], [float("nan")], [1, 2]):
            self.assertIn("error", estimate(dict(sample, daily={**daily, key: values}), inputs))
        for change in (dict(daily_units={**units, key: "inch"}), dict(timezone="Unknown"),
                       dict(daily=dict(daily, time=["2000-01-01"])), dict(daily=dict(daily, precipitation_sum=[None]))):
            self.assertIn("error", estimate(dict(sample, **change), inputs))
        self.assertIn("error", estimate(sample, dict(inputs, kc=1e308)))

    def test_budget_precision_and_zeroes(self):
        budget = dict(currency="NGN", costs={"a": "0.1", "b": 0.2}, saleable_kg="3",
                      price_per_kg="0.10", price_shocks_pct=["-12.5", "12.5"])
        run = main.simulate_farm_budget
        result = run(budget)
        self.assertEqual(result["total_cost"], "0.3")
        self.assertEqual(result["base"]["profit"], "0")
        self.assertEqual([s["profit"] for s in result["scenarios"]], ["-0.0375", "0.0375"])
        self.assertEqual(result, run(budget))
        third = run(dict(budget, costs={"a": 1}, price_per_kg=3))
        self.assertEqual(third["break_even_price_per_kg"], "0.333334")
        self.assertEqual(third["base"]["break_even_kg"], "0.333334")
        zero = run(dict(budget, saleable_kg=0, price_per_kg=0))
        self.assertIsNone(zero["break_even_price_per_kg"])
        self.assertIsNone(zero["base"]["break_even_kg"])
        self.assertEqual(zero["base"]["profit"], "-0.3")

    def test_budget_invalid_inputs(self):
        budget = dict(currency="NGN", costs={"private": 20}, saleable_kg=1,
                      price_per_kg=30, price_shocks_pct=[])
        for change in (dict(currency=""), dict(costs={}), dict(costs={"private": -1}),
                       dict(saleable_kg=True), dict(price_per_kg=float("inf")), dict(price_per_kg="1e9"),
                       dict(price_shocks_pct=[-101]), dict(price_shocks_pct=[1]*21),
                       dict(saleable_kg="0.0000001"), dict(extra=1)):
            result = main.simulate_farm_budget(dict(budget, **change))
            self.assertEqual(set(result), {"error"})
            self.assertNotIn("private", result["error"])

    def test_weather_events_and_missing_evidence(self):
        from datetime import UTC, datetime, timedelta
        today = datetime.now(UTC).date()
        dates = [(today + timedelta(days=i)).isoformat() for i in range(4)]
        daily = dict(time=dates, precipitation_sum=[2, 2, 1, 3], temperature_2m_min=[-2, -3, 1, 2],
                     temperature_2m_max=[1, 2, 3, 4], windspeed_10m_max=[1, 1, 2, 2])
        units = dict(precipitation_sum="mm", temperature_2m_min="°C", temperature_2m_max="°C",
                     windspeed_10m_max="km/h")
        sample = dict(timezone="UTC", daily=daily, daily_units=units)
        rule = dict(source="Synthetic", min_air_c=0, max_daily_mm=1, max_wind_kmh=1)
        assess = main.assess_weather_risks
        events = assess(sample, rule)["events"]
        self.assertEqual([(e["metric"], e["days"], e["extreme_date"]) for e in events], [
            ("min_air_c", 2, dates[1]), ("max_daily_mm", 2, dates[0]),
            ("max_wind_kmh", 2, dates[2]), ("max_daily_mm", 1, dates[3])])
        for change in (dict(max_wind_kmh=-1), dict(max_air_c=-1), dict(source=" "),
                       dict(min_air_c=True), dict(max_daily_mm=float("inf")), dict(extra=1)):
            self.assertIn("error", assess(sample, dict(rule, **change)))
        for change in (dict(timezone="Unknown"), dict(daily_units=dict(units, windspeed_10m_max="mph")),
                       dict(daily=dict(daily, time=dates[::-1])), dict(daily=dict(daily, windspeed_10m_max=[0])),
                       dict(daily=dict(daily, windspeed_10m_max=[True]*4)),
                       dict(daily=dict(daily, precipitation_sum=[None]*4))):
            self.assertEqual(assess(dict(sample, **change), rule)["status"], "insufficient_evidence")

    def test_planting_requires_complete_evidence(self):
        from datetime import UTC, datetime
        today = datetime.now(UTC).date().isoformat()
        daily = dict(time=[today], precipitation_sum=[0], temperature_2m_min=[-1], temperature_2m_max=[1])
        units = dict(precipitation_sum="mm", temperature_2m_min="°C", temperature_2m_max="°C")
        sample = dict(timezone="UTC", daily=daily, daily_units=units)
        rule = dict(crop="Test", region="Test", source="Fixture", days=1,
                    min_total_mm=0, max_total_mm=0, min_air_c=-1, max_air_c=1)
        assess = main.assess_planting_window
        self.assertEqual(assess(sample, rule)["matching_starts"], [today])
        for change in (dict(days=2), dict(days=True), dict(min_total_mm=1), dict(max_air_c=-2),
                       dict(min_air_c=float("nan")), dict(region="")):
            self.assertIn("error", assess(sample, dict(rule, **change)))
        for change in (dict(timezone="Invalid"), dict(daily_units=dict(units, precipitation_sum="inch")),
                       dict(daily=dict(daily, time=["2000-01-01"])), dict(daily=dict(daily, precipitation_sum=[None])),
                       dict(daily=dict(daily, temperature_2m_max=[]))):
            self.assertIn("error", assess(dict(sample, **change), rule))

    def test_invalid_inputs(self):
        for value in (-1, 2.5, True, "NaN", "inf"):
            args = dict(plant_count=value, area=1, area_unit="hectare")
            self.assertIn("error", main.calculate_agro_metric("plant_density", args))
        for value in ("2026-03-08T02:30", "2026-11-01T01:30"):
            self.assertIn("error", main.get_timestamp(value, "America/New_York"))
            self.assertIn("error", main.convert_time(value, "America/New_York", "UTC"))

    @patch.object(main, "LOCATIONIQ_API_KEY", None)
    @patch("farmerconnect_mcp.transport.get", return_value=MagicMock())
    def test_town_lookup(self, get):
        town = dict(name="Ikorodu", latitude=6.6, longitude=3.5, country="Nigeria")
        get.return_value.json.return_value = {"results": [town]}
        self.assertEqual(main.forward_geocode("Ikorodu", "ng")["lng"], 3.5)
        self.assertEqual(get.call_args.kwargs["params"]["countryCode"], "NG")
        get.return_value.json.return_value = {"results": [town, dict(town, latitude=7)]}
        self.assertEqual(len(main.forward_geocode("Ikorodu")["candidates"]), 2)
        get.return_value.json.return_value = {}
        self.assertEqual(main.forward_geocode("missing")["status"], "NOT_FOUND")
        self.assertIn("error", main.get_weather_now(6, 3))
        self.assertIn("error", main.get_weather_forecast(6, 3))
        get.reset_mock()
        self.assertIn("error", main.get_weather_now(91, 0))
        self.assertIn("error", main.get_weather_forecast(0, -181))
        get.assert_not_called()
