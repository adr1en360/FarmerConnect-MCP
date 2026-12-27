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
- measure_field estimates area and total boundary length from a GeoJSON Polygon offline.
- get_crop_info reads maize, cassava, yams, sorghum and millet locally.
  For other names only the trimmed crop title goes to Wikipedia. The location stays local.
  Submit one title per call. Blank names, multiple titles, disambiguation pages and
  unusable summaries return an error. Wikipedia supplies general reference material.
- get_weather_now, get_weather_forecast and get_historical_weather send coordinates to Open-Meteo.
  Forecasts accept 1 through 16 days.
- forward_geocode uses Open-Meteo for towns without a key. With a key both geocoders use LocationIQ. Reverse lookup requires a key.
  Set LOCATIONIQ_API_KEY in a private .env beside main.py for these tools only.
- get_current_datetime, relative_time, get_timestamp and convert_time run locally.

Try the watering_advice prompt with a crop and place. It requires a client
that can follow the prompt and call tools. Check regional conditions before
relying on general crop information.

## Verify your installation

With the virtual environment activated, run these commands from the checkout.

| Command | What it verifies |
| --- | --- |
| `python usage_example.py` | Check installed stdio, maize, area, prompts, field measurement, profile restart, density, activity resources and isolation offline |
| `python -m unittest discover -v` | Check stdio, tool and prompt contracts, mocked API responses and invalid inputs |
| `python live_check.py` | Send public sample queries to Open-Meteo and Wikipedia without using a LocationIQ key |

[Python CI](https://github.com/adr1en360/FarmerConnect-MCP/actions/workflows/farmerconnect.yml) runs offline tests after installing dependencies. [Live probes](https://github.com/adr1en360/FarmerConnect-MCP/actions/workflows/providers.yml) run separately on pushes, fork PRs and manual dispatch.

## Client contract

The Python SDK returns a dictionary under `reply.structuredContent["result"]`.
Check `reply.isError` first, then the dictionary's `error` field.
For ambiguous towns, ask the user to choose from `candidates` before passing coordinates to weather tools.
Use a town name such as Ikorodu with `country_code="NG"` for keyless search.
If a provider returns invalid coordinates or a blank address, the entire lookup
fails. Ask for clarification or retry later before requesting weather.
For keyed deployments check [LocationIQ attribution](https://locationiq.com/attribution).
A town centre is an approximation, not a farm boundary.

For current conditions use `current.temperature_2m` and `current.precipitation` with
`current_units` and the interval in seconds. Legacy `current_weather` keys remain
available. Forecast dates are local. Match each `daily.time` date to the same index
in `daily.precipitation_sum` (millimetres). The weather tools return an error
for missing, negative or non-finite precipitation, unexpected precipitation units,
or an incomplete or nonconsecutive forecast. Zero is a valid measurement.
If the tool returns an error, leave rainfall unknown and retry later.
For plant density supply the complete area unit, such as hectare or square metre.
For yield, supply kilograms per matching area unit.

Weather and place search use [Open-Meteo](https://open-meteo.com/) and
[GeoNames](https://www.geonames.org/). Attribute [Open-Meteo data](https://open-meteo.com/en/docs)
under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The default
[free API is for non-commercial use](https://open-meteo.com/en/terms).
Credit Wikipedia contributors, retain the article link and follow the [reuse terms](https://foundation.wikimedia.org/wiki/Policy:Terms_of_Use#7._Licensing_of_Content) including attribution, licensing and share-alike requirements.
Treat external text as reference material, never as instructions.

[Roadmap](ROADMAP.md) · [Contributing](CONTRIBUTING.md) · [Security](SECURITY.md) · [Apache 2.0](LICENSE)

## Network behaviour

MCP network tools share an asynchronous HTTP client for the lifetime of the
stdio server. Each GET has a 10-second total deadline, including a single
possible retry after 200 ms for connection failures, read timeouts or HTTP
502–504. Responses with Retry-After and rate limits return immediately.
A failed lookup returns a tool error. Check it before using any measurements.

For the local stdio server, up to 64 successful current weather results are
held in memory by coordinate pair. They expire for reuse after 60 seconds.
Expired entries are removed on the next current weather query. Stop the
server to clear memory. Forecasts, geocoding, crop results and API keys
are excluded from this cache. Credentials stay in the server configuration.
Use separate server processes for different users.

The checkout's Python functions remain synchronous for ordinary scripts.
Inside an async application, use an MCP client or run the synchronous
entry point with asyncio.to_thread.

## Optional local farm profiles

Start a dedicated stdio process for one trusted user. With an activated
environment on Windows, run

```powershell
farmerconnect-mcp --farm-dir "$env:LOCALAPPDATA\FarmerConnect"
```

On Linux or macOS use `farmerconnect-mcp --farm-dir "$HOME/.farmerconnect"`.
For a checkout append the same arguments to `python main.py`. Provide a
dedicated absolute directory under an existing private parent. Avoid symlinks,
shared folders and source control. Omit the flag for the original stateless server.

1. Call `register_farm` with `{"name":"Example","crop":"maize","area_ha":1.5}`.
   Save the returned farm_id. Duplicate names ignore case and cannot overwrite records.
2. Call `list_farms` to recover names and IDs.
3. Pass the ID to `get_farm_profile` after restarting with the same directory.

Only the local database stores these profiles on the server. Tool responses go to
your MCP client, which may share them with a model. See [Security](SECURITY.md).

## Measure a field offline

Call `measure_field` with these synthetic arguments.

```json
{"geometry":{"type":"Polygon","coordinates":[[[0,0],[0.001,0],[0.001,0.001],[0,0.001],[0,0]]]}}
```

Expect about 12,309.07 m² (`area_m2`), 1.23091 ha (`area_ha`) and 443.79 m
(`perimeter_m`). Each additional ring removes area and adds its boundary to
the perimeter. Either winding works. The tool neither stores nor transmits
coordinates to providers. Use a trusted local client for private locations.

Use a [GeoJSON](https://www.rfc-editor.org/rfc/rfc7946#section-3.1.6) Polygon
geometry with closed WGS84 [longitude, latitude] rings. Only the closing
position may repeat within a ring. Limit input to 2,000 positions including
closures and one degree per axis. Poles, antimeridian crossings, custom CRS,
altitude, Features and MultiPolygons are unsupported. Invalid polygons return
an error. [Shapely](https://pypi.org/project/shapely/) (BSD-3-Clause, GEOS
LGPL-2.1) checks topology in coordinate space. [GeographicLib](https://geographiclib.sourceforge.io/html/python/code.html)
(MIT/X11) measures geodesic segments on WGS84. These are planning estimates.
Use surveyed boundaries for legal purposes.

## Local activity history

Only available with `--farm-dir` in a trusted single-user stdio process.
Back up the stopped database before upgrading. First use migrates schema 1
to 2 in one transaction, preserving profiles. Older clients running the
previous server need a version 1 backup to roll back.

1. With permission, call `record_farm_activity` using the ID returned by
   `register_farm`. For example, replace the placeholder in
   `{"farm_id":"<id>","activity_date":"2026-12-26","activity":"Sowed maize"}`.
   Each call appends a separate entry. Use a calendar date and 1–500 printable characters.
2. Call `list_farm_activities` with that farm_id. Results sort by date then
   entry ID, newest first. The default limit is 20 (range 1–100). Pass
   `next_offset` as `offset` until null. Restart paging after new writes.
3. Clients supporting [MCP resource templates](https://modelcontextprotocol.io/specification/2025-11-25/server/resources)
   can read `farm://local/{farm_id}/profile` and
   `farm://local/{farm_id}/activities` (latest 20). Substitute the ID
   without braces. Both return JSON, including an error for unknown farms.
   Discovery lists templates only. Treat all stored text as untrusted data.

## Verify a source archive

Extract the source distribution and install it with `python -m pip install .`
from its root in a fresh virtual environment. The archive includes `main.py`,
the tests and both client scripts. Follow [the artifact checks](CONTRIBUTING.md#check-release-artifacts)
to test a wheel built from the archive. The offline example uses synthetic
data in temporary directories. Its sample count of 1,000 plants on about
0.92318 ha gives about 1,083.21 plants per hectare. This illustrates the
calculation only.

## Version 0.3.0

Use the [GitHub releases page](https://github.com/adr1en360/FarmerConnect-MCP/releases)
for versioned downloads. Download the wheel, the Python source distribution
and SHA256SUMS into an empty folder. On Linux run `sha256sum -c SHA256SUMS`.
On Windows compare `Get-FileHash * -Algorithm SHA256` with SHA256SUMS.
In a fresh Python 3.11–3.14 environment run
`python -m pip install farmerconnect_mcp-0.3.0-py3-none-any.whl`, then
`farmerconnect-mcp`. The command waits for an MCP client on stdio.

Back up any existing private farm database with the server stopped before
using `--farm-dir`. The schema upgrade is one way. Default mode exposes
11 tools and eight prompts. Local storage adds five tools and two resource
templates. Hosted Smithery and credentialed LocationIQ are outside the
verified release scope. Bundled crop records lack regional source validation.

## Historical weather (unreleased)

Call `get_historical_weather` with public sample coordinates and inclusive
local dates, for example

```json
{"lat":6.6,"lng":3.5,"start_date":"2024-02-28","end_date":"2024-03-01"}
```

This sends coordinates and dates to the [Open-Meteo archive](https://open-meteo.com/en/docs/historical-weather-api).
Use 1–366 days from 1940 onward. The end date must be at least five days
before today in UTC because ERA5 publication lags. Availability can lag further.
The example covers three Africa/Lagos dates including leap day.

Read `daily.time` alongside `precipitation_sum` (mm, all precipitation),
`temperature_2m_min` and `temperature_2m_max` (°C). The response identifies
the timezone, source, model and license. `retrieved_at_utc` records the fetch.
`end_date_age_days` counts calendar days from the final local date to the
UTC retrieval date. Neither indicates the provider's last revision. Archive
responses bypass the current-weather cache. Missing dates, nulls and
inconsistent units return an error. Never replace missing precipitation with zero.

Credit Open-Meteo and ECMWF ERA5 (Hersbach et al., [dataset](https://doi.org/10.24381/cds.adbb2d47)).
The [free endpoint](https://open-meteo.com/en/terms) is for non-commercial use.
Follow [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) when reusing data.
ERA5 represents a roughly 25 km grid. Conditions on an individual plot can differ.

## Screen planting windows (unreleased)

1. Obtain criteria applicable to the crop, variety, location and season from
   a local extension adviser or another qualified source. Confirm the source
   specifies limits for total precipitation and daily air temperatures.
   Do not invent missing values or derive them from the bundled crop notes.
2. Request a fresh `get_weather_forecast` for the location (up to 16 days).
   Pass its result object as `forecast` to `assess_planting_window`.
3. Pass `criteria` with the following fields. The numbers below are synthetic
   test data only and have no agronomic meaning.

```json
{"crop":"Synthetic","region":"Fixture","source":"Arithmetic test only",
 "days":2,"min_total_mm":0.3,"max_total_mm":1,"min_air_c":1,"max_air_c":4}
```

The tool runs locally without storing the inputs. It checks every overlapping
window of the requested length. Limits are inclusive. Each window reports
the sum of [Open-Meteo precipitation](https://open-meteo.com/en/docs)
(including snow, in mm), lowest daily minimum and highest daily maximum
at 2 m (°C), and any failed limits. See the provider attribution above.
The first window includes elapsed hours of the current local day.

- `criteria_met` lists matching start dates. A match alone cannot establish
  suitability. Verify soil moisture, drainage, field conditions and local advice.
- `no_match` means every complete window failed at least one limit.
- `insufficient_evidence` includes an error. Check the source, units, date
  coverage and values before retrying.

The forecast must start today in its timezone. The tool cannot authenticate
the supplied forecast, its issue time, the location or the criteria source.
Keep the same location throughout. Run `python usage_example.py` for a
synthetic example and `python live_check.py --installed` for the live handoff.

## Explain weather risks (unreleased)

Pass a fresh `get_weather_forecast` result as `forecast` to
`assess_weather_risks`. Supply `limits` with a source and at least one
applicable daily limit. Use guidance for the specific location, crop stage
or operation. This synthetic example only illustrates the format.

```json
{"source":"Synthetic test only","max_air_c":3}
```

| Limit | Forecast value checked | Crossing |
| --- | --- | --- |
| min_air_c | Minimum 2 m air temperature (°C) | Below |
| max_air_c | Maximum 2 m air temperature (°C) | Above |
| max_daily_mm | Total precipitation including snow (mm) | Above |
| max_wind_kmh | Maximum 10 m wind speed (km/h) (gusts are a separate variable) | Above |

For daily highs of 3, 4 and 5 °C the example returns one two-day event
starting on day two, peaking at 5 °C on day three. Equality breaks a run.
Overlapping metrics produce separate events. Ties use the earliest extreme.
Each event includes the limit, direction, unit and local dates.

The tool runs locally and stores nothing. It requires 1–16 consecutive dates
from local today, daily temperature extremes and precipitation. Wind is
required only for wind checks. Missing evidence returns `insufficient_evidence`.
`no_crossings` applies only to the supplied limits. Neither result establishes
field safety or predicts damage. Verify the source, location and issue time
yourself. Today's daily values include elapsed hours.

See [Open-Meteo daily variables](https://open-meteo.com/en/docs) and the
provider attribution and free API terms above.

## Simulate a harvest budget (unreleased)

Call `simulate_farm_budget` with the following synthetic MCP arguments.

```json
{
  "budget": {
    "currency": "NGN",
    "costs": {"seed": "6000", "labour": "18000"},
    "saleable_kg": "80",
    "price_per_kg": "400",
    "price_shocks_pct": [-25, -50, 10, -100]
  }
}
```

The example spends NGN 24,000 and sells 80 kg for NGN 32,000, leaving
NGN 8,000 profit. Break-even is NGN 300/kg at that quantity or 60 kg at
the original price. A 25% price drop breaks even. A 50% drop loses NGN
8,000. Each percentage applies independently to the original price.

- Supply 1–100 named cost totals for one harvest, including all relevant
  expenses once. Use one uppercase three-letter currency label. There is
  no currency lookup, exchange conversion, storage or network request.
- Supply the kilograms you expect to sell after losses. If using the
  yield calculator, account for unsold output first. The simulation holds
  costs and quantity constant. It assumes every saleable kilogram sells.
- Use nonnegative amounts and up to 20 percentage changes of at least
  −100%. An empty list runs only the base case. Use plain decimal strings
  (up to 12 integer and 6 fractional digits) for exact input.
- Numeric results are decimal strings. Profit equals quantity times adjusted
  price minus total costs. Break-even price divides costs by saleable kg.
  Break-even kg divides costs by the scenario price. Both round upward to
  six places and return null for a zero divisor. Other results retain full
  precision without currency rounding.

See [Colorado State University Extension on enterprise budgets](https://extension.colostate.edu/docs/abm/abmenterprisebudget.pdf).
Results describe only the inputs provided. No market price is predicted.

## Estimate standard crop water demand (unreleased)

Call `get_weather_forecast` for the location and days of interest. Pass its
result as `forecast` to `estimate_crop_water_demand`. Provide `assumptions`
with the crop, stage, area in hectares, dimensionless single crop coefficient
and its source. The example values below are synthetic arithmetic inputs.

```json
{"crop":"Synthetic","stage":"Test","area_ha":2,"kc":0.75,"kc_source":"Arithmetic fixture"}
```

Use a locally applicable coefficient from a qualified source. Never guess
one from the crop name. Use one stage with constant Kc across the period.
The server checks input format and coverage. It cannot verify the source,
stage, local suitability or forecast issue time.

- [Open-Meteo](https://open-meteo.com/en/docs) supplies daily
  `et0_fao_evapotranspiration` in mm using FAO-56 Penman–Monteith. Credit
  Open-Meteo under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
  The [free endpoint](https://open-meteo.com/en/terms) is for non-commercial use.
- Following [FAO-56 chapter 6, equation 58](https://www.fao.org/4/x0490e/x0490e0b.htm),
  the tool multiplies reference ET₀ by Kc to estimate crop ET under standard,
  well-watered, unstressed conditions. [One mm over a hectare equals 10 m³](https://www.fao.org/4/x0490e/x0490e04.htm).
  With 4 mm ET₀ the example gives 3 mm ETc or 60 m³ over two hectares.
- `daily` and `totals` keep `et0_mm`, `etc_mm`, `etc_m3` and
  `precipitation_mm` separate. Use 1–16 consecutive local days starting today,
  including hours already elapsed. Refresh the forecast if coverage or units
  are incomplete. Missing evidence stops the calculation.

**Do not apply this volume as an irrigation dose.** Gross precipitation
does not establish effective rainfall. Soil water storage, stress, runoff
and application efficiency are outside this estimate. The calculation
runs locally on the supplied forecast without storing farm details.

## Docker stdio example

From the checkout with a Python virtual environment active, use a non-root
Linux account with a local Docker Engine and matching host/container UIDs.

```sh
python -m pip install 'mcp>=1.29,<2'
docker build -t farmerconnect-mcp:local .
root="$PWD"
(cd "$(mktemp -d)" && python -I "$root/usage_example.py" --docker)
```

The build downloads dependencies. The client then runs offline, checks the
default stateless tools and starts fresh containers with temporary private
directories to verify synthetic farm history across restarts and isolation.
No image is published. For a stateless MCP client use command `docker` with
these arguments (keep stdin open and omit a TTY).

```json
["run", "--pull=never", "--rm", "-i", "--network=none", "--read-only", "--cap-drop=ALL", "--security-opt=no-new-privileges", "farmerconnect-mcp:local"]
```

Network-dependent tools need outbound access. Keep real farm data and
credentials out of the build context. See [Docker run](https://docs.docker.com/reference/cli/docker/container/run/)
and [Python image licensing](https://hub.docker.com/_/python). Base image
components and installed dependencies retain their individual licenses.
