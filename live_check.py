"""Optional provider probe. Uses public example locations and no credentials."""
import asyncio
import sys
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def run():
    server = StdioServerParameters(command=sys.executable, args=[str(Path(__file__).with_name("main.py"))],
                                   env={"LOCATIONIQ_API_KEY": ""})
    failed = []
    async with stdio_client(server) as streams, ClientSession(*streams) as client:
        await client.initialize()
        coords = dict(lat=6.6, lng=3.5)
        for name, args, check in [
            ("forward_geocode", dict(place_name="Ikorodu", country_code="NG"),
             lambda r: any(6 < p["lat"] < 7 and 3 < p["lng"] < 4 for p in r.get("candidates", [r]))),
            ("get_weather_now", coords, lambda r: "precipitation" in r["current_units"]),
            ("get_weather_forecast", dict(**coords, days=3), lambda r: len(r["daily"]["time"]) == 3),
            ("get_crop_info", dict(crop_name="Rice", location="Nigeria"), lambda r: bool(r["summary"])),
        ]:
            reply = await client.call_tool(name, args)
            try:
                ok = not reply.isError and check(reply.structuredContent["result"])
            except (KeyError, TypeError):
                ok = False
            print(name, "PASS" if ok else "FAIL", flush=True)
            if not ok:
                failed.append(name)
    if failed:
        raise SystemExit("Failed providers for " + ", ".join(failed))


if __name__ == "__main__":
    asyncio.run(run())
