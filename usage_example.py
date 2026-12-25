"""Run a real, offline MCP client against the installed command."""
import asyncio

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def run_example():
    server = StdioServerParameters(command="farmerconnect-mcp")
    async with stdio_client(server) as streams, ClientSession(*streams) as client:
        await client.initialize()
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
        print("Instructions for the host, not a live forecast:", prompt.messages[0].content.text)


if __name__ == "__main__":
    asyncio.run(run_example())
