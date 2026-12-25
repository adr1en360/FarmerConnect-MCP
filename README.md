# FarmerConnect MCP

[![smithery badge](https://smithery.ai/badge/@adr1en360/farmerconnect-mcp)](https://smithery.ai/server/@adr1en360/farmerconnect-mcp)
[![Hosted on Smithery](https://img.shields.io/badge/Hosted%20on-Smithery-0047BB?style=flat)](https://smithery.ai/)

A local Python MCP server for farm calculations, crop reference data and weather queries.
For example, ask a client to calculate the area of a 20 m by 30 m plot, then
look up maize in the local database. The expected area is 600 square metres.

## Start on Windows

Use Python 3.11 or later. In PowerShell run

```powershell
git clone https://github.com/adr1en360/FarmerConnect-MCP.git
cd FarmerConnect-MCP
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install .
.\.venv\Scripts\python.exe -m unittest discover -v
.\.venv\Scripts\python.exe main.py
```

On Linux or macOS use `python3 -m venv .venv` and substitute
`.venv/bin/python` for the Windows interpreter above. Installation includes the farmerconnect-mcp command and
dependencies. Use farmerconnect-mcp from the activated environment or run main.py from the checkout.
The server waits for an MCP client on stdio. Stop a manual run with Ctrl+C.

## Connect a client

Replace both paths with absolute paths on your machine. Merge the entry into
your existing configuration and restart the client.

Claude Desktop configuration

```json
{"mcpServers":{"farmerconnect":{"command":"C:/src/FarmerConnect-MCP/.venv/Scripts/python.exe","args":["C:/src/FarmerConnect-MCP/main.py"]}}}
```

VS Code workspace file .vscode/mcp.json

```json
{"servers":{"farmerconnect":{"type":"stdio","command":"C:/src/FarmerConnect-MCP/.venv/Scripts/python.exe","args":["C:/src/FarmerConnect-MCP/main.py"]}}}
```

## Tools and data boundaries

- calculate_agro_metric handles area, density, yield and conversions from kg to pounds or metres to feet.
- get_crop_info reads maize, cassava, yams, sorghum and millet locally.
  Other crop names go to Wikipedia. The location argument does not tailor local records.
- get_weather_now and get_weather_forecast send coordinates to Open-Meteo.
  Forecasts accept 1 through 16 days.
- forward_geocode uses Open-Meteo for towns without a key. With a key both geocoders use LocationIQ. Reverse lookup requires a key.
  Set LOCATIONIQ_API_KEY in a private .env beside main.py for these tools only.
- get_current_datetime, relative_time, get_timestamp and convert_time run locally.

Try the watering_advice prompt with a crop and place. It requires a client
that can follow the prompt and call tools. Check regional conditions before
relying on general crop information.

## Open work

Verify the hosted Smithery deployment separately from stdio, add regional
sources for crop records, and test ambiguous local times across daylight saving changes.

[Contributing](CONTRIBUTING.md) · [Security](SECURITY.md) · [Apache 2.0](LICENSE)
