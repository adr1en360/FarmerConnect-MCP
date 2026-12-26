"""Typed Open-Meteo adapter. No MCP registration or credential handling here."""
from datetime import date, timedelta
from typing import Annotated, Any, Literal, Protocol

import httpx

if __package__:
    from . import transport
else:
    import transport
from pydantic import BaseModel, ConfigDict, Field, FiniteFloat


class WeatherUnavailable(Exception):
    """The service did not return usable weather data."""


class WeatherProvider(Protocol):
    async def current(self, lat: float, lng: float) -> dict[str, Any]: ...

    async def forecast(self, lat: float, lng: float, days: int) -> dict[str, Any]: ...


class _Payload(BaseModel):
    # Keep provider metadata, including timezone, units and additional series.
    model_config = ConfigDict(strict=True, extra="allow")


Precipitation = Annotated[FiniteFloat, Field(ge=0)]


class _Conditions(_Payload):
    temperature_2m: FiniteFloat
    precipitation: Precipitation
    interval: Annotated[int, Field(gt=0)]


class _CurrentUnits(_Payload):
    precipitation: Literal["mm"]
    temperature_2m: str


class _Current(_Payload):
    current: _Conditions
    current_units: _CurrentUnits


class _Daily(_Payload):
    time: list[str]
    precipitation_sum: list[Precipitation]


class _DailyUnits(_Payload):
    precipitation_sum: Literal["mm"]


class _Forecast(_Payload):
    daily: _Daily
    daily_units: _DailyUnits

    def check_dates(self, days: int) -> None:
        dates = self.daily.time
        if len(dates) != days or len(self.daily.precipitation_sum) != days:
            raise ValueError("Incomplete forecast")
        first = date.fromisoformat(dates[0])
        if any(day != (first + timedelta(days=i)).isoformat() for i, day in enumerate(dates)):
            raise ValueError("Expected consecutive local dates")


_LEGACY_FIELDS = {
    "temperature": "temperature_2m", "windspeed": "wind_speed_10m",
    "winddirection": "wind_direction_10m", "weathercode": "weather_code",
    "is_day": "is_day", "time": "time", "interval": "interval",
}


class OpenMeteo:
    def __init__(self, *, timeout: float):
        self.timeout = timeout

    async def _fetch(self, lat: float, lng: float, **options: str | int) -> Any:
        try:
            response = await transport.get(
                "https://api.open-meteo.com/v1/forecast",
                params={"latitude": lat, "longitude": lng, **options},
                timeout=self.timeout,
            )
            response.raise_for_status()
            return response.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise WeatherUnavailable from exc

    async def current(self, lat: float, lng: float) -> dict[str, Any]:
        raw = await self._fetch(
            lat, lng, current="temperature_2m,precipitation,wind_speed_10m,"
                              "weather_code,wind_direction_10m,is_day",
        )
        try:
            data = _Current.model_validate(raw).model_dump()
        except ValueError as exc:
            raise WeatherUnavailable from exc
        for key in ("current", "current_units"):
            target = "current_weather" if key == "current" else "current_weather_units"
            data[target] = {old: data[key].get(new) for old, new in _LEGACY_FIELDS.items()}
        return data

    async def forecast(self, lat: float, lng: float, days: int) -> dict[str, Any]:
        raw = await self._fetch(
            lat, lng, forecast_days=days, timezone="auto",
            daily="weathercode,temperature_2m_max,temperature_2m_min,"
                  "precipitation_sum,windspeed_10m_max",
        )
        try:
            result = _Forecast.model_validate(raw)
            result.check_dates(days)
        except (ValueError, OverflowError) as exc:
            raise WeatherUnavailable from exc
        return result.model_dump()
