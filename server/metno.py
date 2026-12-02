"""
metno.py — the backup forecast: MET Norway Locationforecast 2.0 (user, 2026-12-01:
"work on the backup" after Open-Meteo answered every request with 503 "The service
is overloaded" and the morning's advice failed).

Free, no key, global, about 9.5 days ahead. Returns the SAME shapes as Open-Meteo's
weather.fetch_weather (one day) and weather.fetch_range (a trip window), so nothing
downstream can tell which provider ran — except the `provider` field, which is there
for the log. Verified against the live API 2026-12-01; the differences that matter:

  1. Times are UTC and no timezone is given. Local days and hours come from the
     phone's IANA zone when it sends one, else a fixed offset from the longitude.
  2. The series starts at the current hour: today's hours already gone are absent,
     so today's lo/hi are the rest of the day. Hourly for ~60 h, then 6-hourly.
  3. probability_of_precipitation exists only in the Nordics. Elsewhere `rain` is 0
     and wetness rides on isRain (from the symbol), which every rain rule ORs in.
  4. Terms of service: an identifying User-Agent (generic — no personal details)
     and coordinates at most 4 decimals.
"""

import asyncio
import datetime as dt
import os
import re
from typing import Annotated
from zoneinfo import ZoneInfo

import httpx
from pydantic import BeforeValidator

import weather

# A public API's address, fixed like Open-Meteo's (weather.BASE_URL): this service
# has no .env, and a backup that ran only once configured would be off when needed.
# OA_METNO_URL overrides it (a mirror, a test).
URL = os.environ.get("OA_METNO_URL", "https://api.met.no/weatherapi/locationforecast/2.0/complete")
USER_AGENT = "personal-weather-client/1.0 (+https://github.com)"
TIMEOUT_S = 8

# symbol_code (its _day / _night / _polartwilight suffix removed) -> WMO code.
# Sleet has no WMO twin: it is wet, so it maps to freezing rain (isRain), never snow.
SYMBOL_WMO = {
    "clearsky": 0, "fair": 1, "partlycloudy": 2, "cloudy": 3, "fog": 45,
    "lightrain": 61, "rain": 63, "heavyrain": 65,
    "lightrainshowers": 80, "rainshowers": 81, "heavyrainshowers": 82,
    "lightsleet": 66, "sleet": 67, "heavysleet": 67,
    "lightsleetshowers": 66, "sleetshowers": 67, "heavysleetshowers": 67,
    "lightsnow": 71, "snow": 73, "heavysnow": 75,
    "lightsnowshowers": 85, "snowshowers": 85, "heavysnowshowers": 86,
    # MET's own legend spells two thunder symbols with a double s
    # ("lightssnowshowersandthunder", "lightssleetshowersandthunder"); kept as written.
    "lightssnowshowers": 85, "lightssleetshowers": 66,
}
THUNDER_WMO = 95
_IANA = re.compile(r"^[A-Za-z][A-Za-z0-9_+\-/]{0,63}$")


def wmo(symbol: str | None) -> int | None:
    """A MET symbol as a WMO code; None for an unknown one (it is skipped)."""
    if not symbol:
        return None
    base = re.sub(r"_(day|night|polartwilight)$", "", symbol)
    if base.endswith("andthunder"):
        # Snow with thunder keeps its snow code: isSnow drives the snow-gear rules,
        # and thunder only changes the words (pre-push gate). Rain or sleet with
        # thunder is a thunderstorm, which is wet.
        under = SYMBOL_WMO.get(base[: -len("andthunder")])
        return under if under in weather.SNOW_CODES else THUNDER_WMO
    return SYMBOL_WMO.get(base)


def zone_name(v: object) -> str | None:
    """A request's zone, if it is shaped like an IANA name; whether it EXISTS is
    zone()'s question, which falls back to the longitude rather than failing."""
    return v if isinstance(v, str) and _IANA.match(v) else None


# A request field: the phone's IANA zone, for the backup only (MET speaks UTC; the day and
# its hours are the wearer's). Malformed is None, never a 422 — the morning push must not
# fail over a clock.
Zone = Annotated[str | None, BeforeValidator(zone_name)]


def zone(tz: str | None, lon: float) -> tuple[dt.tzinfo, str]:
    """The zone local days are read in: the phone's own when it is a real IANA name,
    else a whole-hour offset from the longitude (an hour out at DST, which only the
    backup of a backup ever sees)."""
    if tz and _IANA.match(tz):
        try:
            return ZoneInfo(tz), tz
        except (KeyError, ValueError):   # ZoneInfoNotFoundError is a KeyError
            pass
    hours = max(-12, min(14, round(lon / 15)))
    return dt.timezone(dt.timedelta(hours=hours)), f"UTC{hours:+d}"


async def _series(lat: float, lon: float) -> list[dict]:
    # httpx's timeout bounds each step, not the whole: a slow drip of chunks could
    # outlast the app's wait. The deadline is on the request entire (pre-push gate).
    return await asyncio.wait_for(_fetch_series(lat, lon), TIMEOUT_S)


async def _fetch_series(lat: float, lon: float) -> list[dict]:
    async with httpx.AsyncClient(timeout=TIMEOUT_S, headers={"User-Agent": USER_AGENT}) as client:
        r = await client.get(URL, params={"lat": round(lat, 4), "lon": round(lon, 4)})
        r.raise_for_status()
        ts = r.json()["properties"]["timeseries"]
    if not ts:
        raise ValueError("met.no returned no timeseries")
    return ts


def _entries(ts: list[dict], tzinfo: dt.tzinfo) -> dict[str, list[dict]]:
    """The series as plain records, grouped by LOCAL date."""
    out: dict[str, list[dict]] = {}
    for e in ts:
        t = dt.datetime.fromisoformat(e["time"].replace("Z", "+00:00")).astimezone(tzinfo)
        data = e.get("data") or {}
        inst = (data.get("instant") or {}).get("details") or {}
        if inst.get("air_temperature") is None:
            continue
        one, six = data.get("next_1_hours"), data.get("next_6_hours")
        nxt = one or six or {}
        details = nxt.get("details") or {}
        rec = {
            "hour": t.hour,
            "air": inst["air_temperature"],
            "feel": inst.get("apparent_air_temperature"),
            "wind": inst.get("wind_speed") or 0,
            "code": wmo((nxt.get("summary") or {}).get("symbol_code")),
            "pop": details.get("probability_of_precipitation"),
            # The 6-hour block's own extremes, where the series has gone 6-hourly and
            # the block ends inside this day (a later one belongs partly to tomorrow).
            "six": (six or {}).get("details") if not one and t.hour + 6 <= 24 else None,
        }
        out.setdefault(t.date().isoformat(), []).append(rec)
    return out


def _extremes(recs: list[dict]) -> tuple[float, float]:
    vals = [r["air"] for r in recs]
    for r in recs:
        for k in ("air_temperature_min", "air_temperature_max"):
            if r["six"] and r["six"].get(k) is not None:
                vals.append(r["six"][k])
    return min(vals), max(vals)


def _code(recs: list[dict]) -> int:
    """The day's sky: the most severe hour, as Open-Meteo's daily code is."""
    codes = [r["code"] for r in recs if r["code"] is not None]
    return max(codes) if codes else 3


def _flags(recs: list[dict]) -> dict:
    """Snow and rain from EVERY hour, not from the one code that names the day: snow
    then showers is code 81, and isSnow is what the snow-gear rules read (pre-push gate)."""
    codes = {r["code"] for r in recs}
    return {"isSnow": bool(codes & weather.SNOW_CODES), "isRain": bool(codes & weather.RAIN_CODES)}


def _rain_known(recs: list[dict]) -> bool:
    return any(r["pop"] is not None for r in recs)


def _rain(recs: list[dict]) -> int:
    pops = [r["pop"] for r in recs if r["pop"] is not None]
    return round(max(pops)) if pops else 0


async def fetch_day(lat: float, lon: float, day: int = 0, tz: str | None = None) -> dict:
    """weather.fetch_weather's dict, from MET Norway. day: 0 = today, 1 = tomorrow."""
    tzinfo, name = zone(tz, lon)
    by_date = _entries(await _series(lat, lon), tzinfo)
    date = (dt.datetime.now(tzinfo).date() + dt.timedelta(days=day)).isoformat()
    recs = by_date.get(date)
    if not recs:
        raise ValueError("met.no does not cover the day asked for")
    lo_f, hi_f = _extremes(recs)
    lo, hi = round(lo_f), round(hi_f)
    feels = [r["feel"] for r in recs if r["feel"] is not None]
    code = _code(recs)
    emoji, desc = weather.WMO.get(code, ("🌡️", "—"))
    hourly = {r["hour"]: r for r in recs}

    def hour_temp(h: int):
        r = hourly.get(h)
        return round(r["air"]) if r else None

    hours = [[h, round(r["air"], 1), round(r["feel"], 1) if r["feel"] is not None else None]
             for h, r in sorted(hourly.items()) if h >= weather.PLAN_FROM]
    return {
        "date": date,
        "timezone": name,
        "code": code,
        "emoji": emoji,
        "desc": desc,
        "lo": lo,
        "hi": hi,
        "swing": hi - lo,
        "feelsLo": round(min(feels)) if feels else lo,
        "feelsHi": round(max(feels)) if feels else hi,
        "rain": _rain(recs),
        # False where MET gives no probability (outside the Nordics): the phone shows
        # "rain", not "rain 0%", while the rules read isRain (pre-push gate).
        "rainKnown": _rain_known(recs),
        "wind": round(max(r["wind"] for r in recs)),
        "morning": hour_temp(8),
        "midday": hour_temp(13),
        "evening": hour_temp(19),
        **_flags(recs),
        "hours": hours,
        "provider": "met.no",
    }


async def fetch_range(lat: float, lon: float, start: str, end: str, tz: str | None = None) -> dict:
    """weather.fetch_range's {mode, days, summary}, from MET Norway. Every day of the
    window must be covered: half a trip's forecast is not a packing list."""
    tzinfo, name = zone(tz, lon)
    by_date = _entries(await _series(lat, lon), tzinfo)
    s, e = dt.date.fromisoformat(start), dt.date.fromisoformat(end)
    today = dt.datetime.now(tzinfo).date().isoformat()
    days = []
    for i in range((e - s).days + 1):
        date = (s + dt.timedelta(days=i)).isoformat()
        recs = by_date.get(date)
        # A day the series only starts or ends inside is not that day's weather: the
        # first must reach back to the morning (today excepted — its past hours are
        # gone, trap 2) and the last record must reach the evening.
        if not recs or max(r["hour"] for r in recs) < 18 or (
                date != today and min(r["hour"] for r in recs) > 6):
            raise ValueError("met.no does not cover the whole window")
        lo, hi = _extremes(recs)
        days.append({**weather._day(date=date, code=_code(recs), lo=lo, hi=hi,
                                    rain=_rain(recs), wind=max(r["wind"] for r in recs)),
                     **_flags(recs), "rainKnown": _rain_known(recs)})
    if not days:
        raise ValueError("empty window")
    summary = weather._summarize(days, "forecast", name)
    return {"mode": "forecast", "days": days, "summary": summary, "provider": "met.no"}
