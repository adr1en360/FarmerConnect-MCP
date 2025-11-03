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
API_USERNAME=your_meteomatics_username
API_PASSWORD=your_meteomatics_password
LOCATIONIQ_API_KEY=your_locationiq_api_key
```

## Usage

Start the MCP server:

```bash
python main.py
```

### Available Tools

#### 1. calculate_agro_metric
```python
response = calculate_agro_metric(calculation_type: str, inputs: Dict[str, Any])
```
Supports:
- Land area calculation
- Plant density
- Yield estimation
- Weight conversion (kg ↔ lbs)
- Length conversion (meters ↔ feet)

#### 2. get_weather_now
```python
response = get_weather_now(lat: float, lng: float)
```

#### 3. forward_geocode
```python
response = forward_geocode(place_name: str)
```

#### 4. reverse_geocode
```python
response = reverse_geocode(lat: float, lng: float)
```

#### 5. get_current_datetime
```python
response = get_current_datetime()
```

## API Dependencies

- Meteomatics API (weather data)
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
