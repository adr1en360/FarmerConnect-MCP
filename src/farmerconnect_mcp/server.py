import datetime
import json
import logging
import os
from typing import Dict, Any, Optional
import requests
import requests_cache
import pytz
from pydantic import BaseModel, Field
from mcp.server.fastmcp import FastMCP, Context
from smithery.decorators import smithery

class ConfigSchema(BaseModel):
    """
    Defines the configuration schema for the server.
    This configuration is optional. Geocoding tools will be disabled if the API key is not provided.
    """
    LOCATIONIQ_API_KEY: Optional[str] = Field(
        None,
        description="LocationIQ API Key for geocoding functions. Can be set in session configuration.",
        env="LOCATIONIQ_API_KEY"
    )

logging.basicConfig(level=logging.INFO)

mcp = FastMCP("farmerconnect-mcp")

@smithery.server(config_schema=ConfigSchema)
def create_server():
    requests_cache.install_cache(
        'location_cache',
        backend='sqlite',
        urls_expire_after={
            'us1.locationiq.com': 2629746,
            'default': 0
        },
        allowable_methods=['GET']
    )
    return mcp

# --- Pydantic Input Models ---

class GetCropInfoInput(BaseModel):
    crop_name: str = Field(..., description="The common name of the crop (e.g., 'maize', 'cassava').")
    location: str = Field(..., description="The location (e.g., 'Kenya', 'Nigeria') to provide context.")

class CalculateAgroMetricInput(BaseModel):
    calculation_type: str = Field(..., description="The type of calculation to perform.")
    inputs: Dict[str, Any] = Field(..., description="Input parameters required for the chosen calculation.")

class GetWeatherNowInput(BaseModel):
    lat: float = Field(..., description="Latitude of the location.")
    lng: float = Field(..., description="Longitude of the location.")

class GetWeatherForecastInput(BaseModel):
    lat: float = Field(..., description="Latitude of the location.")
    lng: float = Field(..., description="Longitude of the location.")
    days: int = Field(7, description="Number of days to forecast (default is 7, max is 16).")

class ForwardGeocodeInput(BaseModel):
    place_name: str = Field(..., description="The human-readable location name (e.g., a country, a state).")

class ReverseGeocodeInput(BaseModel):
    lat: float = Field(..., description="The latitude in decimal degrees.")
    lng: float = Field(..., description="The longitude in decimal degrees.")

class RelativeTimeInput(BaseModel):
    days: int = Field(0, description="Number of days to add/subtract. Defaults to 0.")
    hours: int = Field(0, description="Number of hours to add/subtract. Defaults to 0.")
    minutes: int = Field(0, description="Number of minutes to add/subtract. Defaults to 0.")

class GetTimestampInput(BaseModel):
    time_str: str = Field(..., description="The datetime string, preferably in ISO format.")
    timezone: str = Field("UTC", description="The timezone to assume if time_str is naive. Defaults to 'UTC'.")

class ConvertTimeInput(BaseModel):
    time_str: str = Field(..., description="The naive datetime string (e.g., '2025-11-04T10:00:00').")
    from_timezone: str = Field(..., description="The timezone to interpret 'time_str' in (e.g., 'Africa/Lagos').")
    to_timezone: str = Field(..., description="The target timezone to convert to (e.g., 'Africa/Nairobi').")

# --- AGRICULTURAL TOOLS ---

def _fetch_wikipedia_summary(query: str) -> Optional[Dict[str, Any]]:
    """Helper function to fetch a summary from Wikipedia."""
    logging.info(f"Querying Wikipedia with: '{query}'")
    try:
        session = requests.Session()
        url = "https://en.wikipedia.org/w/api.php"
        params = {
            "action": "query",
            "format": "json",
            "titles": query,
            "prop": "extracts|info",
            "exintro": True,
            "explaintext": True,
            "inprop": "url",
            "redirects": 1,
        }
        headers = {
            'User-Agent': 'FarmerConnectMCP/1.0 (Agricultural Assistant; https://github.com/example/repo)'
        }
        response = session.get(url=url, params=params, headers=headers)
        response.raise_for_status()
        data = response.json()
        pages = data.get("query", {}).get("pages", {})
        page_id = next(iter(pages), None)

        if page_id and page_id != "-1":
            page = pages[page_id]
            return {
                "source": "Wikipedia",
                "query": query,
                "crop_name": page.get("title"),
                "summary": page.get("extract"),
                "url": page.get("fullurl")
            }
        logging.warning(f"No valid Wikipedia page found for query: '{query}'")
        return None
    except requests.exceptions.RequestException as e:
        logging.error(f"Network error on Wikipedia request for '{query}': {str(e)}")
        return {"error": f"Network error while contacting Wikipedia for query: {query}."}
    except Exception as e:
        logging.error(f"An unexpected error occurred during Wikipedia fetch for '{query}': {str(e)}")
        return {"error": f"An unexpected server error occurred during Wikipedia fetch for query: {query}."}

@mcp.tool(annotations={"readOnly": True, "idempotent": True})
def get_crop_info(input: GetCropInfoInput) -> Dict[str, Any]:
    """
    Provides encyclopedic information about a specific crop, prioritizing the given location.
    It first checks a local database, then attempts a location-specific Wikipedia search,
    and finally falls back to a general Wikipedia search for the crop.
    """
    logging.info(f"Fetching info for crop '{input.crop_name}' in '{input.location}'")
    try:
        # 1. Check local database first
        with open('crop_database.json', 'r') as f:
            crop_db = json.load(f)

        crop_name_lower = input.crop_name.lower()
        if crop_name_lower in crop_db:
            logging.info(f"Found '{input.crop_name}' in local crop_database.json.")
            return crop_db[crop_name_lower]

        # 2. If not in local DB, try a location-specific Wikipedia search
        location_query = f"{input.crop_name} in {input.location}"
        logging.info(f"Crop not in local DB. Attempting location-specific search: '{location_query}'")
        result = _fetch_wikipedia_summary(location_query)
        if result and "error" not in result:
            return result

        # 3. If location-specific search fails, fall back to a general crop search
        logging.warning(f"Location-specific search for '{location_query}' failed or yielded no results. Falling back to general search.")
        general_query = input.crop_name
        result = _fetch_wikipedia_summary(general_query)
        if result and "error" not in result:
            return result

        # 4. If all else fails, return a clear error
        logging.error(f"All attempts to find info for '{input.crop_name}' failed.")
        return {"error": f"Could not find information for '{input.crop_name}' in the local database or on Wikipedia."}


    except FileNotFoundError:
        logging.error("crop_database.json not found.")
        return {"error": "Critical server error: Crop database is missing."}
    except Exception as e:
        logging.error(f"An error occurred in get_crop_info: {str(e)}")
        return {"error": f"An unexpected server error occurred: {str(e)}"}


@mcp.tool(annotations={"readOnly": True, "idempotent": True})
def calculate_agro_metric(input: CalculateAgroMetricInput) -> Dict[str, Any]:
    """
    Perform basic agricultural calculations and unit conversions.
    """
    logging.info(f"Calculating agro metric '{input.calculation_type}' with inputs: {input.inputs}")
    try:
        if input.calculation_type == 'land_area':
            length = float(input.inputs['length'])
            width = float(input.inputs['width'])
            area = length * width
            return {"area": area, "unit": f"square {input.inputs['unit']}"}

        elif input.calculation_type == 'plant_density':
            plant_count = int(input.inputs['plant_count'])
            area = float(input.inputs['area'])
            density = plant_count / area
            return {"density": density, "unit": f"plants per square {input.inputs['area_unit']}"}

        elif input.calculation_type == 'yield_estimate':
            area = float(input.inputs['area'])
            avg_yield = float(input.inputs['avg_yield_per_unit'])
            estimate = area * avg_yield
            return {"estimated_yield": estimate, "unit": "kg"}

        elif input.calculation_type == 'convert_weight':
            if input.inputs.get('from_unit') == 'kg' and input.inputs.get('to_unit') == 'lbs':
                value_kg = float(input.inputs['value'])
                value_lbs = value_kg * 2.20462
                return {"value": value_lbs, "unit": "lbs"}
            return {"error": "Unsupported weight conversion"}

        elif input.calculation_type == 'convert_length':
            if input.inputs.get('from_unit') == 'meters' and input.inputs.get('to_unit') == 'feet':
                value_m = float(input.inputs['value'])
                value_ft = value_m * 3.28084
                return {"value": value_ft, "unit": "feet"}
            return {"error": "Unsupported length conversion"}

        else:
            return {"error": f"Unknown calculation_type: {input.calculation_type}"}

    except Exception as e:
        return {"error": f"Error during calculation: {str(e)}", "inputs_received": input.inputs}

# --- WEATHER & GEOLOCATION TOOLS ---

@mcp.tool(annotations={"readOnly": True, "idempotent": True})
def get_weather_now(input: GetWeatherNowInput) -> Dict[str, Any]:
    """
    Fetches the current weather from Open-Meteo.
    """
    url = "https://api.open-meteo.com/v1/forecast"
    params = {
        "latitude": input.lat,
        "longitude": input.lng,
        "current_weather": True,
    }

    try:
        response = requests.get(url, params=params)
        response.raise_for_status()
        data = response.json()
        logging.info("API Request Successful!")
        logging.debug(json.dumps(data, indent=2))
        return data

    except requests.exceptions.RequestException as e:
        logging.error(f"Network error on weather request: {str(e)}")
        return {"error": "Network error", "message": str(e)}

@mcp.tool(annotations={"readOnly": True, "idempotent": True})
def get_weather_forecast(input: GetWeatherForecastInput) -> Dict[str, Any]:
    """
    Fetches the daily weather forecast from Open-Meteo.
    """
    url = "https://api.open-meteo.com/v1/forecast"
    params = {
        "latitude": input.lat,
        "longitude": input.lng,
        "daily": "weathercode,temperature_2m_max,temperature_2m_min,precipitation_sum,windspeed_10m_max",
        "forecast_days": input.days,
        "timezone": "auto"
    }

    try:
        response = requests.get(url, params=params)
        response.raise_for_status()
        data = response.json()
        logging.info("API Request Successful!")
        logging.debug(json.dumps(data, indent=2))
        return data

    except requests.exceptions.RequestException as e:
        logging.error(f"Network error on weather request: {str(e)}")
        return {"error": "Network error", "message": str(e)}


@mcp.tool(annotations={"readOnly": True, "idempotent": True})
def forward_geocode(input: ForwardGeocodeInput, ctx: Context) -> Dict[str, Any]:
    """
    Converts a place name into geographic coordinates.
    """
    session_config = ctx.session_config
    api_key = getattr(session_config, 'LOCATIONIQ_API_KEY', None)
    if not api_key:
        return {"error": "Geocoding API key not configured. Please set it in the session configuration."}

    logging.info(f"Geocoding place name: '{input.place_name}'")
    url = "https://us1.locationiq.com/v1/search"
    params = {
        'key': api_key,
        'q': input.place_name,
        'format': 'json',
        'limit': 1
    }
    try:
        response = requests.get(url, params=params)
        response.raise_for_status()
        data = response.json()

        if not data:
            logging.warning(f"Location not found for: '{input.place_name}'")
            return {"error": "Location not found.", "status": "NOT_FOUND"}

        top_result = data[0]
        return {
            "place_name": input.place_name,
            "formatted_address": top_result.get('display_name'),
            "lat": float(top_result.get('lat')),
            "lng": float(top_result.get('lon')),
        }
    except Exception as e:
        logging.error(f"Geocoding error: {str(e)}")
        return {"error": f"Geocoding error: {str(e)}"}


@mcp.tool(annotations={"readOnly": True, "idempotent": True})
def reverse_geocode(input: ReverseGeocodeInput, ctx: Context) -> Dict[str, Any]:
    """
    Converts geographic coordinates into a place name.
    """
    session_config = ctx.session_config
    api_key = getattr(session_config, 'LOCATIONIQ_API_KEY', None)
    if not api_key:
        return {"error": "Geocoding API key not configured. Please set it in the session configuration."}

    logging.info(f"Reverse geocoding for lat: {input.lat}, lng: {input.lng}")
    url = "https://us1.locationiq.com/v1/reverse"
    params = {
        'key': api_key,
        'lat': input.lat,
        'lon': input.lng,
        'format': 'json'
    }

    try:
        response = requests.get(url, params=params)
        response.raise_for_status()
        data = response.json()

        if 'error' in data:
            logging.warning(f"Reverse geocoding returned error: {data['error']}")
            return {"error": data['error'], "status": "ERROR"}

        return {
            "lat": input.lat,
            "lng": input.lng,
            "formatted_address": data.get('display_name'),
            "status": "OK"
        }
    except Exception as e:
        logging.error(f"Reverse geocoding error: {str(e)}")
        return {"error": f"Reverse geocoding error: {str(e)}"}

# --- TIME UTILITY TOOLS ---

@mcp.tool(annotations={"readOnly": True, "idempotent": True})
def get_current_datetime() -> Dict[str, str]:
    """
    Gets the server's current date and time in UTC.
    """
    logging.info("Getting current UTC datetime")
    now_utc = datetime.datetime.now(pytz.utc)

    return {
        "date": now_utc.strftime("%Y-%m-%d"),
        "time": now_utc.strftime("%H:%M:%S"),
        "timezone": "UTC",
        "full_iso": now_utc.isoformat()
    }


@mcp.tool(annotations={"readOnly": True, "idempotent": True})
def relative_time(input: RelativeTimeInput) -> Dict[str, Any]:
    """
    Gets a datetime relative to now (in UTC) by applying an offset.
    """
    logging.info(f"Calculating relative time with offset: {input.days}d, {input.hours}h, {input.minutes}m")
    try:
        delta = datetime.timedelta(days=input.days, hours=input.hours, minutes=input.minutes)
        now_utc = datetime.datetime.now(pytz.utc)
        relative_dt = now_utc + delta

        return {
            "relative_time_iso": relative_dt.isoformat(),
            "timezone": "UTC",
            "offset_used": {"days": input.days, "hours": input.hours, "minutes": input.minutes}
        }
    except Exception as e:
        logging.error(f"Relative time error: {str(e)}")
        return {"error": f"An unexpected error occurred: {str(e)}"}


@mcp.tool(annotations={"readOnly": True, "idempotent": True})
def get_timestamp(input: GetTimestampInput) -> Dict[str, Any]:
    """
    Converts a datetime string into a Unix timestamp.
    """
    logging.info(f"Getting timestamp for '{input.time_str}' assuming timezone '{input.timezone}'")
    try:
        dt = datetime.datetime.fromisoformat(input.time_str)

        if dt.tzinfo is None:
            tz = pytz.timezone(input.timezone)
            aware_dt = tz.localize(dt)
        else:
            aware_dt = dt

        timestamp = aware_dt.timestamp()
        return {
            "timestamp": timestamp,
            "unit": "seconds",
            "original_time_str": input.time_str,
            "interpreted_timezone": str(aware_dt.tzinfo)
        }
    except pytz.UnknownTimeZoneError as e:
        logging.warning(f"Unknown timezone: {str(e)}")
        return {"error": f"Unknown timezone: {str(e)}"}
    except ValueError as e:
        logging.warning(f"Could not parse time_str: {str(e)}")
        return {"error": f"Could not parse time_str. Expected ISO format (e.g., '2025-11-04T15:30:00'). Error: {str(e)}"}
    except Exception as e:
        logging.error(f"Get timestamp error: {str(e)}")
        return {"error": f"An unexpected error occurred: {str(e)}"}


@mcp.tool(annotations={"readOnly": True, "idempotent": True})
def convert_time(input: ConvertTimeInput) -> Dict[str, Any]:
    """
    Converts a datetime string from one timezone to another.
    """
    logging.info(f"Converting time '{input.time_str}' from {input.from_timezone} to {input.to_timezone}")
    try:
        from_tz = pytz.timezone(input.from_timezone)
        to_tz = pytz.timezone(input.to_timezone)

        naive_dt = datetime.datetime.fromisoformat(input.time_str)

        source_dt = from_tz.localize(naive_dt)

        target_dt = source_dt.astimezone(to_tz)

        return {
            "converted_time": target_dt.isoformat(),
            "timezone": str(to_tz),
            "original_time": input.time_str,
            "original_timezone": str(from_tz)
        }
    except pytz.UnknownTimeZoneError as e:
        logging.warning(f"Unknown timezone: {str(e)}")
        return {"error": f"Unknown timezone. Use format like 'Africa/Lagos'. Error: {str(e)}"}
    except ValueError as e:
        logging.warning(f"Could not parse time_str: {str(e)}")
        return {"error": f"Could not parse time_str. Expected naive ISO format (e.g., '2025-11-04T15:30:00'). Error: {str(e)}"}
    except Exception as e:
        logging.error(f"Convert time error: {str(e)}")
        return {"error": f"An unexpected error occurred: {str(e)}"}


# ---         PROMPTS           ---

@mcp.prompt(
    param_descriptions={
        "place_name": "The common name of the location (e.g., 'Nairobi', 'Lagos')."
    }
)
def get_weather(place_name: str) -> str:
    """
    Get the current temperature and precipitation for a location.
    """
    logging.info(f"Received prompt: /get_weather for '{place_name}'")
    return (
        f"A user wants the current weather for '{place_name}'. "
        "First, you MUST use the `forward_geocode` tool to get the latitude and longitude. "
        "Second, take the 'lat' and 'lng' from the result and use them to call the `get_weather_now` tool. "
        "Finally, present the temperature (t_2m) and precipitation (precip_1h) to the user in a simple, readable sentence."
    )

@mcp.prompt(
    param_descriptions={
        "length": "The length of the land parcel.",
        "width": "The width of the land parcel.",
        "unit": "The unit of measurement for length and width (e.g., 'meters', 'feet')."
    }
)
def calculate_land_area(length: float, width: float, unit: str) -> str:
    """
    Calculate the area of a rectangular piece of land.
    """
    logging.info(f"Received prompt: /calculate_land_area")
    return (
        "A user wants to calculate land area. "
        f"Please call the `calculate_agro_metric` tool with "
        f"calculation_type='land_area' and "
        f"inputs={{'length': {length}, 'width': {width}, 'unit': '{unit}'}}. "
        "Present the final 'area' and 'unit' to the user."
    )

@mcp.prompt(
    param_descriptions={
        "plant_count": "The total number of plants in the area.",
        "area": "The total area of the land.",
        "area_unit": "The unit of measurement for the area (e.g., 'hectare', 'acre')."
    }
)
def calculate_plant_density(plant_count: int, area: float, area_unit: str) -> str:
    """
    Calculate the plant density for a given area.
    """
    logging.info(f"Received prompt: /calculate_plant_density")
    return (
        "A user wants to calculate plant density. "
        f"Please call the `calculate_agro_metric` tool with "
        f"calculation_type='plant_density' and "
        f"inputs={{'plant_count': {plant_count}, 'area': {area}, 'area_unit': '{area_unit}'}}. "
        "Present the final 'density' and 'unit' to the user."
    )

@mcp.prompt(
    param_descriptions={
        "area": "The total area of the land.",
        "area_unit": "The unit for the area measurement (e.g., 'hectare').",
        "avg_yield_per_unit": "The expected yield (in kg) for a single unit of area."
    }
)
def estimate_yield(area: float, area_unit: str, avg_yield_per_unit: float) -> str:
    """
    Estimate the total crop yield (in kg) for a given area.
    """
    logging.info(f"Received prompt: /estimate_yield")
    return (
        "A user wants to estimate crop yield. "
        f"Please call the `calculate_agro_metric` tool with "
        f"calculation_type='yield_estimate' and "
        f"inputs={{'area': {area}, 'avg_yield_per_unit': {avg_yield_per_unit}}}. "
        f"The user's area unit was '{area_unit}', but the calculation is based on the avg_yield_per_unit."
        "Present the final 'estimated_yield' and 'unit' (kg) to the user."
    )

@mcp.prompt(
    param_descriptions={
        "value_kg": "The weight value in kilograms to be converted."
    }
)
def convert_kg_to_lbs(value_kg: float) -> str:
    """
    Convert a weight value from kilograms (kg) to pounds (lbs).
    """
    logging.info(f"Received prompt: /convert_kg_to_lbs")
    return (
        "A user wants to convert weight from kg to lbs. "
        f"Please call the `calculate_agro_metric` tool with "
        f"calculation_type='convert_weight', "
        f"inputs={{'value': {value_kg}, 'from_unit': 'kg', 'to_unit': 'lbs'}}. "
        "Present the final 'value' and 'unit' (lbs) to the user."
    )

@mcp.prompt(
    param_descriptions={
        "value_meters": "The length value in meters to be converted."
    }
)
def convert_meters_to_feet(value_meters: float) -> str:
    """
    Convert a length value from meters (m) to feet (ft).
    """
    logging.info(f"Received prompt: /convert_meters_to_feet")
    return (
        "A user wants to convert length from meters to feet. "
        f"Please call the `calculate_agro_metric` tool with "
        f"calculation_type='convert_length', "
        f"inputs={{'value': {value_meters}, 'from_unit': 'meters', 'to_unit': 'feet'}}. "
        "Present the final 'value' and 'unit' (feet) to the user."
    )

@mcp.prompt(
    param_descriptions={
        "time_str": "The naive ISO datetime string (e.g., '2025-11-04T10:00:00').",
        "from_timezone": "The source timezone (e.g., 'Africa/Lagos').",
        "to_timezone": "The target timezone (e.g., 'Africa/Nairobi')."
    }
)
def convert_timezone(time_str: str, from_timezone: str, to_timezone: str) -> str:
    """
    Convert a time from one timezone to another.
    """
    logging.info(f"Received prompt: /convert_timezone")
    return (
        "A user wants to convert a time. "
        f"Please call the `convert_time` tool with "
        f"time_str='{time_str}', from_timezone='{from_timezone}', and to_timezone='{to_timezone}'. "
        "Present the final 'converted_time' and 'timezone' to the user."
    )

@mcp.prompt(
    param_descriptions={
        "crop_name": "The common name of the crop (e.g., 'maize').",
        "place_name": "The common name of the location (e.g., 'Kenya')."
    }
)
def watering_advice(crop_name: str, place_name: str) -> str:
    """
    Provides a watering recommendation for a crop based on its needs and the weather forecast.
    """
    logging.info(f"Received prompt: /watering_advice for '{crop_name}' in '{place_name}'")
    return (
        f"A user needs watering advice for '{crop_name}' in '{place_name}'. To answer this, you must follow these steps in order:\n"
        "1. First, call the `get_crop_info` tool with the `crop_name`. From the result, find the general `water_needs` of the crop.\n"
        "2. Second, you must use the `forward_geocode` tool to get the latitude and longitude for the `place_name`.\n"
        "3. Third, take the 'lat' and 'lng' from the geocode result and use them to call the `get_weather_forecast` tool for the next 3 days.\n"
        "4. Finally, synthesize all of this information into a simple, actionable recommendation for the user. Consider the crop's water needs and the amount of precipitation expected in the forecast. "
        "For example, if the crop is drought-tolerant and rain is expected, advise the user that they may not need to water."
    )

# --- RESOURCES ---

@mcp.tool(annotations={"readOnly": True, "idempotent": True})
def get_crop_database() -> Dict[str, Any]:
    """
    Returns the entire crop database, providing cultivation details for multiple crops.
    This tool is a resource that exposes the server's primary knowledge base.
    """
    logging.info("Accessing crop database resource.")
    try:
        with open('crop_database.json', 'r') as f:
            return json.load(f)
    except FileNotFoundError:
        logging.error("crop_database.json not found.")
        return {"error": "Critical server error: Crop database is missing."}
    except Exception as e:
        logging.error(f"An error occurred while reading the crop database: {str(e)}")
        return {"error": "An unexpected server error occurred while accessing the resource."}
