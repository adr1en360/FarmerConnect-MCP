"""Optional provider probe. Uses public example locations and no credentials."""
import argparse
import asyncio
from math import isclose
from datetime import date, datetime
import sys
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


def check_history(result):
    daily = result["daily"]
    units = result["daily_units"]
    retrieved = datetime.fromisoformat(result["retrieved_at_utc"])
    return (
        result["timezone"] == "Africa/Lagos" and result["model"] == "ECMWF ERA5 reanalysis"
        and result["end_date_age_days"] == (retrieved.date() - date(2024, 3, 1)).days
        and daily["time"] == ["2024-02-28", "2024-02-29", "2024-03-01"]
        and units["precipitation_sum"] == "mm"
        and units["temperature_2m_min"] == units["temperature_2m_max"] == "°C"
        and all(mm >= 0 and low <= high for _, mm, low, high in zip(
            daily["time"], daily["precipitation_sum"], daily["temperature_2m_min"],
            daily["temperature_2m_max"], strict=True))
    )


async def run(installed=False):
    server = StdioServerParameters(
        command="farmerconnect-mcp" if installed else sys.executable,
        args=[] if installed else [str(Path(__file__).resolve().with_name("main.py"))],
        env={"LOCATIONIQ_API_KEY": ""},
    )
    failed = []
    async with stdio_client(server) as streams, ClientSession(*streams) as client:
        await client.initialize()
        coords = dict(lat=6.6, lng=3.5)
        for name, args, check in [
            ("forward_geocode", dict(place_name="Ikorodu", country_code="NG"),
             lambda r: any(6 < p["lat"] < 7 and 3 < p["lng"] < 4 for p in r.get("candidates", [r]))),
            ("get_weather_now", coords, lambda r: r["current_units"]["precipitation"] == "mm"
             and r["current"]["precipitation"] >= 0
             and r["current_weather"]["temperature"] == r["current"]["temperature_2m"]),
            ("get_weather_forecast", dict(**coords, days=3), lambda r: len(r["daily"]["time"]) == len(r["daily"]["precipitation_sum"]) == 3
             and r["daily_units"]["precipitation_sum"] == "mm"
             and all(mm >= 0 for mm in r["daily"]["precipitation_sum"])),
            ("get_historical_weather", dict(**coords, start_date="2024-02-28", end_date="2024-03-01"),
             check_history),
            ("get_crop_info", dict(crop_name="Rice", location="Nigeria"), lambda r: r["source"] == "Wikipedia" and r["crop_name"] == "Rice"
             and bool(r["summary"]) and r["url"].startswith("https://en.wikipedia.org/wiki/")),
        ]:
            reply = await client.call_tool(name, args)
            if name == "get_weather_now" and not reply.isError:
                repeated = await client.call_tool(name, args)
                if repeated.isError or repeated.structuredContent != reply.structuredContent:
                    failed.append("current weather repeat")
            try:
                ok = not reply.isError and check(reply.structuredContent["result"])
            except (KeyError, TypeError):
                ok = False
            if ok and name == "get_weather_forecast":
                forecast = reply.structuredContent["result"]
                daily = forecast["daily"]
                # Derive one-day equality bounds solely to test the live handoff.
                mm = daily["precipitation_sum"][0]
                criteria = dict(crop="Synthetic", region="Ikorodu", source="Integration test only",
                                days=1, min_total_mm=mm, max_total_mm=mm,
                                min_air_c=daily["temperature_2m_min"][0],
                                max_air_c=daily["temperature_2m_max"][0])
                screen = await client.call_tool("assess_planting_window", dict(forecast=forecast, criteria=criteria))
                result = {} if screen.isError else screen.structuredContent["result"]
                passed = (result.get("status") == "criteria_met" and len(result["windows"]) == 3
                          and result["matching_starts"][0] == daily["time"][0])
                print("assess_planting_window", "PASS" if passed else "FAIL", flush=True)
                if not passed:
                    failed.append("assess_planting_window")
                wind = daily["windspeed_10m_max"]
                risk = await client.call_tool("assess_weather_risks", {
                    "forecast": forecast,
                    "limits": {"source": "Integration test only", "max_wind_kmh": max(wind)},
                })
                report = {} if risk.isError else risk.structuredContent["result"]
                passed = (report.get("status") == "no_crossings" and report["events"] == []
                          and report["end"] == daily["time"][-1])
                print("assess_weather_risks", "PASS" if passed else "FAIL", flush=True)
                if not passed:
                    failed.append("assess_weather_risks")
                water = await client.call_tool("estimate_crop_water_demand", {
                    "forecast": forecast, "assumptions": dict(crop="Synthetic", stage="Fixture",
                        kc_source="Integration check only", kc=0.5, area_ha=2),
                })
                estimate = {} if water.isError else water.structuredContent["result"]
                reference = daily.get("et0_fao_evapotranspiration", [])
                passed = (len(reference) == 3 and "totals" in estimate
                          and isclose(estimate["totals"]["etc_m3"], sum(reference) * 10)
                          and [row["date"] for row in estimate["daily"]] == daily["time"]
                          and [row["precipitation_mm"] for row in estimate["daily"]] == daily["precipitation_sum"])
                print("estimate_crop_water_demand", "PASS" if passed else "FAIL", flush=True)
                if not passed:
                    failed.append("estimate_crop_water_demand")
            print(name, "PASS" if ok else "FAIL", flush=True)
            if not ok:
                failed.append(name)
    if failed:
        raise SystemExit("Failed providers for " + ", ".join(failed))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--installed", action="store_true", help="Launch farmerconnect-mcp from PATH")
    asyncio.run(run(parser.parse_args().installed))
