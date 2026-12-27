"""Run a real, offline MCP client against the installed command."""
import argparse
import asyncio
import os
from datetime import UTC, datetime, timedelta
import json
import tempfile
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


def server_params(docker, directory=None):
    if not docker:
        args = [] if directory is None else ["--farm-dir", str(directory)]
        return StdioServerParameters(command="farmerconnect-mcp", args=args)

    args = ["run", "--pull=never", "--rm", "-i", "--read-only", "--network=none",
            "--cap-drop=ALL", "--security-opt=no-new-privileges"]
    if directory is not None:
        if not hasattr(os, "getuid") or os.getuid() == 0 or "," in str(directory):
            raise RuntimeError("Use a non-root Linux account and a temporary path without commas")
        directory.mkdir(mode=0o700, exist_ok=True)
        args.extend(["--user", f"{os.getuid()}:{os.getgid()}",
                     "--mount", f"type=bind,src={directory},dst=/private"])
    args.append("farmerconnect-mcp:local")
    if directory is not None:
        args.extend(["--farm-dir", "/private"])
    return StdioServerParameters(command="docker", args=args)


async def run_example(docker=False):
    server = server_params(docker)
    async with stdio_client(server) as streams, ClientSession(*streams) as client:
        await client.initialize()
        tools = {tool.name for tool in (await client.list_tools()).tools}
        if {"register_farm", "record_farm_activity", "list_farm_activities"} & tools or (
            await client.list_resource_templates()
        ).resourceTemplates:
            raise RuntimeError("Persistence enabled without opt-in")
        prompts = {prompt.name for prompt in (await client.list_prompts()).prompts}
        resources = (await client.list_resources()).resources
        print(f"Discovered {len(tools)} tools, {len(prompts)} prompts and {len(resources)} resources")
        if (len(tools), len(prompts), len(resources)) != (16, 8, 0):
            raise RuntimeError("Unexpected default MCP discovery counts")
        if not {"get_crop_info", "get_historical_weather", "calculate_agro_metric", "measure_field"} <= tools or "watering_advice" not in prompts:
            raise RuntimeError("Required MCP capabilities are missing")

        harvest = await client.call_tool("calculate_agro_metric", {
            "calculation_type": "yield_estimate", "inputs": {"area": 2, "avg_yield_per_unit": 40},
        })
        if harvest.isError or harvest.structuredContent["result"] != {"estimated_yield": 80, "unit": "kg"}:
            raise RuntimeError("Unexpected yield estimate")
        budget = dict(currency="NGN", costs={"seed": 6000, "labour": 18000},
                      saleable_kg=harvest.structuredContent["result"]["estimated_yield"],
                      price_per_kg=400, price_shocks_pct=[-25, -50, 10, -100])

        async def simulate(inputs):
            reply = await client.call_tool("simulate_farm_budget", {"budget": inputs})
            if reply.isError:
                raise RuntimeError("Budget protocol error")
            return reply.structuredContent["result"]

        if "error" not in await simulate(dict(budget, price_shocks_pct=[-101])):
            raise RuntimeError("Negative sale price accepted")
        report = await simulate(budget)
        if (report["total_cost"] != "24000" or report["break_even_price_per_kg"] != "300"
                or report["base"]["break_even_kg"] != "60" or report["base"]["revenue"] != "32000"
                or report["base"]["profit"] != "8000" or report["currency"] != "NGN"
                or [s["profit"] for s in report["scenarios"]] != ["0", "-8000", "11200", "-24000"]
                or report["scenarios"][-1]["break_even_kg"] is not None):
            raise RuntimeError("Unexpected budget simulation")
        print("Synthetic yield and budget checks passed")

        today = datetime.now(UTC).date()
        dates = [(today + timedelta(days=i)).isoformat() for i in range(3)]
        sample = dict(timezone="UTC", daily_units=dict(precipitation_sum="mm",
                      temperature_2m_min="°C", temperature_2m_max="°C"),
                      daily=dict(time=dates, precipitation_sum=[0.1, 0.2, 2],
                                 temperature_2m_min=[1, 2, 0], temperature_2m_max=[3, 4, 5]))
        rule = dict(crop="Synthetic", region="Fixture", source="Arithmetic test only",
                    days=2, min_total_mm=0.3, max_total_mm=1, min_air_c=1, max_air_c=4)

        async def screen(criteria):
            reply = await client.call_tool("assess_planting_window", {"forecast": sample, "criteria": criteria})
            if reply.isError:
                raise RuntimeError("Planting screen protocol error")
            return reply.structuredContent["result"]

        if (await screen(dict(rule, source=" ")))["status"] != "insufficient_evidence":
            raise RuntimeError("Accepted missing source")
        result = await screen(rule)
        if (result["matching_starts"] != dates[:1] or result["windows"][0]["total_mm"] != 0.3
                or result["windows"][1]["failed"] != ["max_total_mm", "min_air_c", "max_air_c"]):
            raise RuntimeError("Planting window comparison failed")
        if (await screen(dict(rule, min_total_mm=1)))["status"] != "no_match":
            raise RuntimeError("Expected no matching windows")
        print("Synthetic planting window checks passed")

        async def risks(**limits):
            reply = await client.call_tool("assess_weather_risks", {
                "forecast": sample, "limits": dict(source="Synthetic test only", **limits),
            })
            if reply.isError:
                raise RuntimeError("Risk assessment protocol error")
            return reply.structuredContent["result"]

        if (await risks(max_wind_kmh=1))["status"] != "insufficient_evidence":
            raise RuntimeError("Missing wind accepted")
        report = await risks(max_air_c=3)
        if report["events"] != [dict(metric="max_air_c", direction="above", unit="°C",
                                     limit=3, start=dates[1], end=dates[2], days=2,
                                     extreme=5, extreme_date=dates[2])]:
            raise RuntimeError("Unexpected high temperature event")
        if (await risks(max_air_c=5, min_air_c=0, max_daily_mm=2))["status"] != "no_crossings":
            raise RuntimeError("Equality incorrectly flagged")
        print("Synthetic weather risk checks passed")

        async def demand():
            reply = await client.call_tool("estimate_crop_water_demand", {
                "forecast": sample, "assumptions": dict(crop="Synthetic", stage="Test",
                    kc_source="Arithmetic fixture", kc=0.75, area_ha=2),
            })
            if reply.isError:
                raise RuntimeError("Water demand protocol error")
            return reply.structuredContent["result"]

        if (await demand())["status"] != "insufficient_evidence":
            raise RuntimeError("Missing ET0 accepted")
        sample["daily_units"]["et0_fao_evapotranspiration"] = "mm"
        sample["daily"].update(et0_fao_evapotranspiration=[4, 4, 0], precipitation_sum=[0, 10, 0])
        water = await demand()
        if (water["totals"] != dict(et0_mm=8, precipitation_mm=10, etc_mm=6, etc_m3=120)
                or [row["date"] for row in water["daily"]] != dates
                or [row["etc_mm"] for row in water["daily"]] != [3, 3, 0]):
            raise RuntimeError("Unexpected standard crop demand")
        print("Synthetic water demand checks passed")

        for start, end in (("2023-02-29", "2023-03-01"), ("2024-01-02", "2024-01-01"),
                           ("2024-01-01", "2025-01-01"), ("2099-01-01", "2099-01-02")):
            rejected = await client.call_tool("get_historical_weather", {
                "lat": 6.6, "lng": 3.5, "start_date": start, "end_date": end,
            })
            if rejected.isError or not rejected.structuredContent["result"].get("error"):
                raise RuntimeError("Invalid archive range accepted")

        invalid_place = await client.call_tool(
            "forward_geocode", {"place_name": "Ikorodu", "country_code": "NGA"}
        )
        if invalid_place.isError or "error" not in invalid_place.structuredContent["result"]:
            raise RuntimeError("Expected a structured error for an invalid country filter")

        forecast = await client.call_tool(
            "get_weather_forecast", {"lat": 6.6, "lng": 3.5, "days": 17}
        )
        if forecast.isError or "1 and 16" not in forecast.structuredContent["result"].get("error", ""):
            raise RuntimeError("Forecast duration guard failed")

        invalid = await client.call_tool("calculate_agro_metric", {
            "calculation_type": "plant_density",
            "inputs": {"area": 0, "area_unit": "hectare", "plant_count": 10},
        })
        if invalid.isError or not invalid.structuredContent["result"].get("error"):
            raise RuntimeError("Expected a structured error for zero area")
        # Use the same session to check recovery after a rejected calculation.
        rejected = await client.call_tool(
            "get_crop_info", {"crop_name": "Rice|Wheat", "location": "Nigeria"}
        )
        if rejected.isError or not rejected.structuredContent["result"].get("error"):
            raise RuntimeError("Expected a structured error for multiple crop titles")
        crop = await client.call_tool("get_crop_info", {"crop_name": "maize", "location": "Nigeria"})
        if crop.isError or "planting" not in crop.structuredContent["result"]:
            raise RuntimeError("Installed crop lookup failed")
        print("Maize planting reference:", crop.structuredContent["result"]["planting"])
        area = await client.call_tool("calculate_agro_metric", {
            "calculation_type": "land_area",
            "inputs": {"length": 20, "width": 30, "unit": "meters"},
        })
        if area.isError or area.structuredContent["result"] != {"area": 600, "unit": "square meters"}:
            raise RuntimeError("Land area contract changed")
        print("Plot area:", area.structuredContent["result"])
        async def measure(*rings):
            reply = await client.call_tool("measure_field", {
                "geometry": {"type": "Polygon", "coordinates": list(rings)}
            })
            if reply.isError:
                raise RuntimeError("Field measurement protocol error")
            return reply.structuredContent["result"]

        a, b, c, d = [0, 0], [0.001, 0], [0.001, 0.001], [0, 0.001]
        if "error" not in await measure([a, c, b, d, a]) or "error" not in await measure([a, b, c, d]):
            raise RuntimeError("Accepted crossing or unclosed field")
        outer = [a, b, c, d, a]
        hole = [[0.00025, 0.00025], [0.00075, 0.00025], [0.00075, 0.00075],
                [0.00025, 0.00075], [0.00025, 0.00025]]
        for rings, metres, boundary in [([outer], 12309.07, 443.79),
                                        ([outer, hole], 9231.80, 665.68),
                                        ([outer[::-1], hole], 9231.80, 665.68)]:
            field = await measure(*rings)
            if not (abs(field["area_m2"] - metres) < 0.02
                    and abs(field["perimeter_m"] - boundary) < 0.02
                    and field["area_ha"] == field["area_m2"] / 10000):
                raise RuntimeError("Unexpected field area or boundary length")
        print("Field with exclusion:", field)
        prompt = await client.get_prompt("watering_advice", {"crop_name": "maize", "place_name": "Ikorodu"})
        instructions = prompt.messages[0].content.text
        for term in ("maize", "Ikorodu", "get_weather_forecast"):
            if term not in instructions:
                raise RuntimeError(f"Watering prompt missing {term}")
        print("Instructions for the host, not a live forecast:", instructions)
        return field["area_ha"]


async def profile_example(area_ha, docker=False):
    with tempfile.TemporaryDirectory() as tmp:
        profile = {"name": "Synthetic A", "crop": "maize", "area_ha": area_ha}
        for phase, folder in enumerate(("a", "a", "b")):
            directory = Path(tmp).resolve() / folder
            server = server_params(docker, directory)
            async with stdio_client(server) as streams, ClientSession(*streams) as client:
                await client.initialize()

                async def call(tool, **args):
                    reply = await client.call_tool(tool, args)
                    if reply.isError:
                        raise RuntimeError(f"{tool} failed")
                    return reply.structuredContent["result"]

                async def read(identifier, kind):
                    reply = await client.read_resource(f"farm://local/{identifier}/{kind}")
                    item, = reply.contents
                    if item.mimeType != "application/json":
                        raise RuntimeError("Unexpected farm resource type")
                    return json.loads(item.text)

                templates = (await client.list_resource_templates()).resourceTemplates
                if {t.uriTemplate for t in templates} != {
                    "farm://local/{farm_id}/profile", "farm://local/{farm_id}/activities"
                } or (await client.list_resources()).resources:
                    raise RuntimeError("Unexpected resource discovery")
                if phase == 0:
                    bad = await call("register_farm", **dict(profile, area_ha=-1))
                    if "error" not in bad:
                        raise RuntimeError("Negative area accepted")
                    farm_id = (await call("register_farm", **profile))["farm_id"]
                    event = dict(farm_id=farm_id, activity="Sowed maize", activity_date="2026-02-29")
                    if "error" not in await call("record_farm_activity", **event):
                        raise RuntimeError("Invalid date accepted")
                    event["activity_date"] = "2026-02-28"
                    entry = await call("record_farm_activity", **event)
                    if entry != dict(activity_id=1, activity="Sowed maize", activity_date="2026-02-28"):
                        raise RuntimeError("Unexpected saved entry")
                history = await call("list_farm_activities", farm_id=farm_id)
                if history != await read(farm_id, "activities"):
                    raise RuntimeError("Activity resource mismatch")
                if phase == 2:
                    if "error" not in history or "error" not in await call("record_farm_activity", **event):
                        raise RuntimeError("Activity crossed directory boundary")
                elif history != {"activities": [entry], "next_offset": None}:
                    raise RuntimeError("Activity missing or changed")
                listed = (await call("list_farms"))["farms"]
                saved = await call("get_farm_profile", farm_id=farm_id)
                if saved != await read(farm_id, "profile"):
                    raise RuntimeError("Profile resource mismatch")
                if phase == 2:
                    if listed or "error" not in saved:
                        raise RuntimeError("Farm leaked across directories")
                elif saved != dict(profile, farm_id=farm_id) or listed != [dict(name=profile["name"], farm_id=farm_id)]:
                    raise RuntimeError("Profile changed or missing")
                if phase == 1:
                    density = await call("calculate_agro_metric", calculation_type="plant_density",
                                         inputs={"plant_count": 1000, "area": saved["area_ha"],
                                                 "area_unit": "hectare"})
                    if density["unit"] != "plants per hectare" or not 1083.2 < density["density"] < 1083.3:
                        raise RuntimeError("Measured hectares did not survive the profile restart")
                    print("Density from restored field:", density)
                    other = await call("register_farm", **dict(profile, name="Synthetic B"))
                    if (await read(other["farm_id"], "activities")) != {"activities": [], "next_offset": None}:
                        raise RuntimeError("Activity leaked between farms")
        print("Farm restart and directory isolation passed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--docker", action="store_true", help="Use the local Docker image")
    docker = parser.parse_args().docker
    measured_ha = asyncio.run(run_example(docker))
    asyncio.run(profile_example(measured_ha, docker))
