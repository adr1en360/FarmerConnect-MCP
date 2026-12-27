# 0.4.0 (2026-12-27)

- Run the installed server as a non-root Docker stdio process and test offline workflows with `python usage_example.py --docker`.
- Request daily reference ET₀ with forecasts. Add estimate_crop_water_demand for standard FAO-56 ETc using caller-sourced Kc and hectares.
- Add offline simulate_farm_budget for itemized costs, profit, break-even price and kilograms, and independent sale price changes.
- Add assess_weather_risks for dated forecast crossings of supplied temperature, precipitation and wind limits.
- Add assess_planting_window to compare dated forecasts with caller-sourced local weather limits. Missing evidence returns an error.
- Add get_historical_weather for validated daily ERA5 precipitation and temperature with source, retrieval time and coverage age.

# 0.3.0 (2026-12-26)

- Load local crop records from the server directory regardless of client working directory.
- Use HTTPX with explicit timeouts and remove the global SQLite request cache.
  Geocoding now contacts LocationIQ on each call, which may increase quota use.
- Reject forecast lengths outside 1–16 days and redact geocoder failures.
- Add offline MCP integration tests, a Python CI matrix and client setup examples.
- Install the farmerconnect-mcp command with the five crop records bundled.
- Use keyless town search when LocationIQ is unconfigured. Multiple matches require confirmation.
- Include precipitation and its interval in current conditions. Retain legacy weather keys.
- Supply complete area units for density. Invalid dimensions, fractional counts and ambiguous local times now return errors.
- Verify eleven default tools, eight prompts and five opt-in farm tools, with independent live provider probes.
- Validate Open-Meteo rainfall and consecutive forecast dates in a separate weather provider.
  Incomplete or invalid rainfall series now return a tool error. Valid zeroes and legacy keys are preserved.
- Validate geocoding responses before returning candidates. Boolean coordinates and blank address labels now produce errors.
- Separate bundled crop lookup and Wikipedia validation. Reject ambiguous titles, blank extracts and invalid article links.
- Use asynchronous provider requests with a 10-second deadline, one bounded retry and a 60-second in-memory cache for validated current weather.
- Add optional local SQLite profiles via --farm-dir with register_farm, list_farms and get_farm_profile. Default stdio stays stateless.
- Add offline measure_field for validated GeoJSON polygons with holes, returning square metres, hectares and total boundary metres.
- Add opt-in dated farm activities, paginated history and local profile and activity resource templates. SQLite schema 2 preserves version 1 profiles.
- Include the checkout launcher, test suite, MCP clients and contributor notes in source archives. Verify measured hectares through profile restart and density calculation.
