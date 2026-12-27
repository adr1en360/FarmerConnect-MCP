"""FAO-56 single-coefficient crop evapotranspiration under standard conditions."""
from math import fsum, isfinite
from typing import Annotated, Any, Dict

from pydantic import BaseModel, ConfigDict, Field, FiniteFloat, StringConstraints, TypeAdapter

if __package__:
    from .weather import DailyWeather
else:
    from weather import DailyWeather


Label = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
ReferenceSeries = TypeAdapter(list[Annotated[FiniteFloat, Field(ge=0)]])


class CropStage(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    crop: Label
    stage: Label
    kc_source: Label
    kc: FiniteFloat = Field(gt=0)
    area_ha: FiniteFloat = Field(gt=0)


def estimate_crop_water_demand(forecast: Dict[str, Any], assumptions: Dict[str, Any]) -> Dict[str, Any]:
    """Estimate standard ETc from fresh get_weather_forecast output. Supply crop, stage,
    area_ha, dimensionless kc and kc_source in assumptions. Never guess a coefficient.
    Use only for one stage with constant Kc. Do not use ETc as an irrigation dose.
    """
    try:
        crop = CropStage.model_validate(assumptions)
    except ValueError:
        return {"status": "insufficient_evidence",
                "error": "Supply crop, stage, kc_source and positive numeric kc and area_ha."}
    try:
        data = DailyWeather.from_forecast(forecast)
        key = "et0_fao_evapotranspiration"
        reference = ReferenceSeries.validate_python(forecast["daily"][key], strict=True)
        if forecast["daily_units"][key] != "mm" or len(reference) != len(data.daily.time):
            raise ValueError
    except (ValueError, KeyError):
        return {"status": "insufficient_evidence",
                "error": "Refresh the forecast from local today with complete ET0 and precipitation in mm."}

    rows = []
    try:
        for day, et0, rain in zip(data.daily.time, reference, data.daily.precipitation_sum, strict=True):
            etc = crop.kc * et0
            volume = etc * crop.area_ha * 10
            if not isfinite(etc) or not isfinite(volume) or (et0 > 0 and volume == 0):
                raise OverflowError
            rows.append(dict(date=day, et0_mm=et0, precipitation_mm=rain, etc_mm=etc, etc_m3=volume))
        totals = {name: fsum(row[name] for row in rows)
                  for name in ("et0_mm", "precipitation_mm", "etc_mm", "etc_m3")}
    except OverflowError:
        return {"error": "Values outside the supported numeric range."}

    return {"method": "FAO-56 equation 58, ETc = Kc × ET0",
            "method_url": "https://www.fao.org/4/x0490e/x0490e0b.htm",
            "timezone": data.timezone, "assumptions": crop.model_dump(), "daily": rows, "totals": totals,
            "limitations": "Standard unstressed crop and constant caller-supplied Kc. Includes all of today. "
                           "Verify source, stage and forecast freshness. Precipitation is separate. "
                           "No soil water balance, effective rainfall or irrigation dose calculated."}
