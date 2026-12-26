"""Run a real, offline MCP client against the installed command."""
import asyncio
import tempfile
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def run_example():
    server = StdioServerParameters(command="farmerconnect-mcp")
    async with stdio_client(server) as streams, ClientSession(*streams) as client:
        await client.initialize()
        tools = {tool.name for tool in (await client.list_tools()).tools}
        if "register_farm" in tools:
            raise RuntimeError("Persistence enabled without opt-in")
        prompts = {prompt.name for prompt in (await client.list_prompts()).prompts}
        resources = (await client.list_resources()).resources
        print(f"Discovered {len(tools)} tools, {len(prompts)} prompts and {len(resources)} resources")
        if not {"get_crop_info", "calculate_agro_metric"} <= tools or "watering_advice" not in prompts:
            raise RuntimeError("Required MCP capabilities are missing")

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
        prompt = await client.get_prompt("watering_advice", {"crop_name": "maize", "place_name": "Ikorodu"})
        instructions = prompt.messages[0].content.text
        for term in ("maize", "Ikorodu", "get_weather_forecast"):
            if term not in instructions:
                raise RuntimeError(f"Watering prompt missing {term}")
        print("Instructions for the host, not a live forecast:", instructions)


async def profile_example():
    with tempfile.TemporaryDirectory() as tmp:
        profile = {"name": "Synthetic A", "crop": "maize", "area_ha": 1.5}
        for phase, folder in enumerate(("a", "a", "b")):
            directory = Path(tmp).resolve() / folder
            server = StdioServerParameters(command="farmerconnect-mcp", args=["--farm-dir", str(directory)])
            async with stdio_client(server) as streams, ClientSession(*streams) as client:
                await client.initialize()

                async def call(tool, **args):
                    reply = await client.call_tool(tool, args)
                    if reply.isError:
                        raise RuntimeError(f"{tool} failed")
                    return reply.structuredContent["result"]

                if phase == 0:
                    bad = await call("register_farm", **dict(profile, area_ha=-1))
                    if "error" not in bad:
                        raise RuntimeError("Negative area accepted")
                    farm_id = (await call("register_farm", **profile))["farm_id"]
                listed = (await call("list_farms"))["farms"]
                saved = await call("get_farm_profile", farm_id=farm_id)
                if phase == 2:
                    if listed or "error" not in saved:
                        raise RuntimeError("Farm leaked across directories")
                elif saved != dict(profile, farm_id=farm_id) or listed != [dict(name=profile["name"], farm_id=farm_id)]:
                    raise RuntimeError("Profile changed or missing")
        print("Farm restart and directory isolation passed")


if __name__ == "__main__":
    asyncio.run(run_example())
    asyncio.run(profile_example())
