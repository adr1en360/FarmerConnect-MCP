"""Typed Open-Meteo adapter. No MCP registration or credential handling here."""
from datetime import UTC, date, datetime, timedelta
from typing import Annotated, Any, Literal, Protocol

import httpx
import pytz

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

    async def history(self, lat: float, lng: float, start: date, end: date) -> dict[str, Any]: ...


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


class _TemperatureDays(_Daily):
    temperature_2m_min: list[FiniteFloat]
    temperature_2m_max: list[FiniteFloat]


class _TemperatureUnits(_DailyUnits):
    temperature_2m_min: Literal["°C"]
    temperature_2m_max: Literal["°C"]


class DailyWeather(BaseModel):
    model_config = ConfigDict(strict=True)
    timezone: str
    daily: _TemperatureDays
    daily_units: _TemperatureUnits

    @classmethod
    def from_forecast(cls, forecast: dict, minimum_days: int = 1):
        data = cls.model_validate(forecast)
        count = len(data.daily.time)
        if not minimum_days <= count <= 16:
            raise ValueError("Invalid forecast length")
        try:
            today = datetime.now(pytz.timezone(data.timezone)).date()
        except pytz.UnknownTimeZoneError as exc:
            raise ValueError("Unknown forecast timezone") from exc
        data.check(today, today + timedelta(days=count - 1))
        return data

    def check(self, start: date, end: date) -> None:
        days = self.daily
        expected = [(start + timedelta(days=i)).isoformat() for i in range((end - start).days + 1)]
        if not self.timezone.strip() or days.time != expected:
            raise ValueError("Missing timezone or incorrect coverage")
        for _, _, low, high in zip(days.time, days.precipitation_sum, days.temperature_2m_min,
                                   days.temperature_2m_max, strict=True):
            if low > high:
                raise ValueError("Inconsistent temperature range")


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

    async def _fetch(self, lat: float, lng: float, *, archive: bool = False, **options: str | int) -> Any:
        try:
            response = await transport.get(
                "https://archive-api.open-meteo.com/v1/archive" if archive else "https://api.open-meteo.com/v1/forecast",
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
                  "precipitation_sum,windspeed_10m_max,et0_fao_evapotranspiration",
        )
        try:
            result = _Forecast.model_validate(raw)
            result.check_dates(days)
        except (ValueError, OverflowError) as exc:
            raise WeatherUnavailable from exc
        return result.model_dump()

    async def history(self, lat: float, lng: float, start: date, end: date) -> dict[str, Any]:
        raw = await self._fetch(
            lat, lng, archive=True, start_date=start.isoformat(), end_date=end.isoformat(),
            models="era5", timezone="auto", daily="precipitation_sum,temperature_2m_min,temperature_2m_max",
        )
        try:
            result = DailyWeather.model_validate(raw)
            result.check(start, end)
        except ValueError as exc:
            raise WeatherUnavailable from exc
        now = datetime.now(UTC)
        return {
            "daily": result.daily.model_dump(include={"time", "precipitation_sum", "temperature_2m_min", "temperature_2m_max"}),
            "daily_units": result.daily_units.model_dump(include={"precipitation_sum", "temperature_2m_min", "temperature_2m_max"}),
            "timezone": result.timezone,
            "source": "Open-Meteo Historical Weather API",
            "source_url": "https://open-meteo.com/en/docs/historical-weather-api",
            "model": "ECMWF ERA5 reanalysis",
            "license": "CC BY 4.0",
            "retrieved_at_utc": now.isoformat(),
            "end_date_age_days": (now.date() - end).days,
        }
