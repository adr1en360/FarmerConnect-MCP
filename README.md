# FarmerConnect MCP

A Model Context Protocol (MCP) service that provides agricultural calculations and location-based weather data for AI agents to assist farmers.

## Features

- **Agricultural Calculations**
  - Land area computation
  - Plant density calculations
  - Yield estimations
  - Unit conversions (weight and length)

- **Weather Services**
  - Current weather data (temperature and precipitation)
  - Location-based weather information

- **Geolocation Services**
  - Forward geocoding (place name to coordinates)
  - Reverse geocoding (coordinates to place name)
  - Location caching for improved performance

## Installation

```bash
# Clone the repository
git clone https://github.com/yourusername/FarmerConnect-MCP.git
cd FarmerConnect-MCP

# Create and activate virtual environment
python -m venv env
.\env\Scripts\activate  # Windows

# Install dependencies
pip install -r requirements.txt
```

## Configuration

Create a `.env` file in the root directory with the following variables:

```env
LOCATIONIQ_API_KEY=your_locationiq_api_key
```

## Usage

Start the MCP server:

```bash
python main.py
```

### Available Tools

#### 1. `calculate_agro_metric`
Performs basic agricultural calculations and unit conversions.

- **`calculation_type`** (str): The type of calculation to perform.
  - `land_area`: Calculates the area of a rectangular plot of land.
    - **`inputs`**:
      - `length` (float): The length of the land.
      - `width` (float): The width of the land.
      - `unit` (str): The unit of measurement (e.g., "meters").
  - `plant_density`: Calculates the number of plants per unit area.
    - **`inputs`**:
      - `plant_count` (int): The total number of plants.
      - `area` (float): The total area of the land.
      - `area_unit` (str): The unit of area (e.g., "hectare").
  - `yield_estimate`: Estimates the total yield from a given area.
    - **`inputs`**:
      - `area` (float): The total area of the land.
      - `avg_yield_per_unit` (float): The average yield per unit of area.
  - `convert_weight`: Converts weight between kilograms and pounds.
    - **`inputs`**:
      - `value` (float): The value to convert.
      - `from_unit` (str): The starting unit (`kg` or `lbs`).
      - `to_unit` (str): The target unit (`kg` or `lbs`).
  - `convert_length`: Converts length between meters and feet.
    - **`inputs`**:
      - `value` (float): The value to convert.
      - `from_unit` (str): The starting unit (`meters` or `feet`).
      - `to_unit` (str): The target unit (`meters` or `feet`).

#### 2. `get_weather_now`
Fetches the current weather (temperature, precipitation, cloud cover, wind) from Open-Meteo.

- **`lat`** (float): Latitude of the location.
- **`lng`** (float): Longitude of the location.

#### 3. `get_weather_forecast`
Fetches the daily weather forecast from Open-Meteo.

- **`lat`** (float): Latitude of the location.
- **`lng`** (float): Longitude of the location.
- **`days`** (int, optional): Number of days to forecast (default is 7, max is 16).

#### 4. `forward_geocode`
Converts a place name into geographic coordinates (latitude and longitude).

- **`place_name`** (str): The human-readable location name.

#### 5. `reverse_geocode`
Converts geographic coordinates into a human-readable place name.

- **`lat`** (float): Latitude.
- **`lng`** (float): Longitude.

#### 6. `get_current_datetime`
Gets the server's current date and time.

## API Dependencies

- Open-Meteo API (weather data)
- LocationIQ API (geocoding services)

## Caching

The service implements request caching for location queries:
- Cache duration: 48 hours for LocationIQ requests
- Cache storage: SQLite backend
- Cached methods: GET requests only

## License

This project is licensed under the MIT License - see the [LICENSE](LICENSE) file for details.

---

For more information about Model Context Protocol, visit the [official MCP documentation](https://github.com/microsoft/semantic-kernel/tree/main/python/semantic-kernel/semantic_kernel/connectors/ai/open_ai/model_context_protocol).
