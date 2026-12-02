"""
weather.py — Open-Meteo fetch. JS twin: fetchWeatherLocal() in app/www/index.html.

No API key. Returns a structured weather dict for a given day (0=today, 1=tomorrow),
with morning/midday/evening hourly temps in the location's LOCAL time (timezone=auto).

Trips (2026-07-13): fetch_range() covers a multi-day trip window and fetch_normals()
covers a trip beyond the forecast horizon. Both return the SAME {mode, days[],
summary{}} shape so callers and prompts never branch on which one ran.

Verified against the live API 2026-07-12 — three traps encoded below:
  1. The forecast window is today-92d … today+15d and it HARD-ERRORS (HTTP 400)
     outside it. It does not clamp and does not return empty.
  2. The ARCHIVE api silently returns nulls for precipitation_probability_max
     (HTTP 200, units "undefined"). Never request it there — derive rain from
     precipitation_sum instead.
  3. Open-Meteo bills by variables x time-span: one 10-year span ~= 261 calls,
     ten 4-day spans = 10 calls. Always fan out per-year.
"""

import asyncio
import datetime as dt
import statistics
import httpx

# WMO weather-code → (emoji, description). Ported verbatim from index.html.
WMO = {
    0: ("☀️", "Clear sky"),
    1: ("🌤️", "Mainly clear"),
    2: ("⛅", "Partly cloudy"),
    3: ("☁️", "Overcast"),
    45: ("🌫️", "Fog"),
    48: ("🌫️", "Rime fog"),
    51: ("🌦️", "Light drizzle"),
    53: ("🌦️", "Drizzle"),
    55: ("🌧️", "Heavy drizzle"),
    61: ("🌦️", "Light rain"),
    63: ("🌧️", "Rain"),
    65: ("🌧️", "Heavy rain"),
    66: ("🌧️", "Freezing rain"),
    67: ("🌧️", "Freezing rain"),
    71: ("🌨️", "Light snow"),
    73: ("🌨️", "Snow"),
    75: ("❄️", "Heavy snow"),
    77: ("🌨️", "Snow grains"),
    80: ("🌦️", "Rain showers"),
    81: ("🌧️", "Rain showers"),
    82: ("⛈️", "Violent showers"),
    85: ("🌨️", "Snow showers"),
    86: ("❄️", "Snow showers"),
    95: ("⛈️", "Thunderstorm"),
    96: ("⛈️", "Storm w/ hail"),
    99: ("⛈️", "Storm w/ hail"),
}
SNOW_CODES = {71, 73, 75, 77, 85, 86}
RAIN_CODES = {51, 53, 55, 61, 63, 65, 66, 67, 80, 81, 82, 95, 96, 99}

BASE_URL = "https://api.open-meteo.com/v1/forecast"
ARCHIVE_URL = "https://archive-api.open-meteo.com/v1/archive"

# Open-Meteo serves today + 15 more days. Past that the API 400s (verified).
FORECAST_HORIZON_DAYS = 15
# Years of history averaged for the "typical for this window" path.
NORMALS_YEARS = 10
# Open-Meteo 429s a 10-wide burst — throttle, and refuse to call it a "normal"
# if too few years survive (verified 2026-07-13; see _archive_year).
NORMALS_CONCURRENCY = 3
NORMALS_MIN_YEARS = 8
# A day counts as wet above this much precipitation. 0.1mm is drizzle noise.
WET_DAY_MM = 1.0

# Daily vars available in BOTH endpoints. Note the deliberate absence of
# precipitation_probability_max — see trap 2 in the module docstring.
_COMMON_DAILY = [
    "temperature_2m_max",
    "temperature_2m_min",
    "precipitation_sum",
    "wind_speed_10m_max",
    "weather_code",
]


def _summarize(days: list[dict], mode: str, timezone: str | None) -> dict:
    """Trip-level summary. Packing is driven by the RANGE and the wet-day count,
    not by any single day's mean — a 7-19C week needs layers a 13C mean hides."""
    los = [d["lo"] for d in days]
    his = [d["hi"] for d in days]
    wet = [d for d in days if d["isRain"] or d["rain"] >= 50]
    return {
        "mode": mode,
        "timezone": timezone,
        "nDays": len(days),
        "loMin": min(los),
        "hiMax": max(his),
        "swing": max(his) - min(los),  # across the WHOLE trip, not one day
        "rainDays": len(wet),
        "windMax": max(d["wind"] for d in days),
        "isSnow": any(d["isSnow"] for d in days),
        "isRain": bool(wet),
    }


def _day(date: str, code: int, lo: float, hi: float, rain: int, wind: float) -> dict:
    emoji, desc = WMO.get(code, ("🌡️", "—"))
    return {
        "date": date,
        "code": code,
        "emoji": emoji,
        "desc": desc,
        "lo": round(lo),
        "hi": round(hi),
        "rain": rain,
        "wind": round(wind),
        "isSnow": code in SNOW_CODES,
        "isRain": code in RAIN_CODES,
    }


def horizon_days_from(today: dt.date, start: dt.date) -> int:
    return (start - today).days


async def fetch_range(lat: float, lon: float, start: str, end: str) -> dict:
    """Real forecast for a trip window. Caller must have checked the window is
    inside FORECAST_HORIZON_DAYS — outside it Open-Meteo 400s rather than clamp."""
    params = {
        "latitude": lat,
        "longitude": lon,
        "daily": ",".join(_COMMON_DAILY + ["precipitation_probability_max"]),
        "timezone": "auto",
        "wind_speed_unit": "ms",
        "start_date": start,
        "end_date": end,
    }
    async with httpx.AsyncClient(timeout=20) as client:
        r = await client.get(BASE_URL, params=params)
        r.raise_for_status()
        d = r.json()

    daily = d["daily"]
    days = [
        _day(
            date=daily["time"][i],
            code=daily["weather_code"][i],
            lo=daily["temperature_2m_min"][i],
            hi=daily["temperature_2m_max"][i],
            rain=daily["precipitation_probability_max"][i] or 0,
            wind=daily["wind_speed_10m_max"][i] or 0,
        )
        for i in range(len(daily["time"]))
    ]
    if not days:
        raise ValueError("forecast returned no days")
    return {"mode": "forecast", "days": days, "summary": _summarize(days, "forecast", d.get("timezone"))}


async def _archive_year(
    client: httpx.AsyncClient,
    sem: asyncio.Semaphore,
    point: tuple[float, float],       # (lat, lon) — paired, like the window below
    window: tuple[dt.date, dt.date],  # (start, end) — one calendar window, always paired
    year: int,
    daily: list[str] | None = None,
) -> dict[str, list] | None:
    """One year's slice of the same calendar window. None if that year is
    genuinely unusable (e.g. a Feb-29 window in a common year).

    Returns Open-Meteo's `daily` object, which is a dict of PARALLEL ARRAYS
    ({"time": [...], "temperature_2m_min": [...]}), not a list of day records.
    This was annotated `list[dict]` — backwards — and every caller indexes it
    as a dict, which is where all eleven of this file's mypy errors came from.

    Open-Meteo 429s ("Too many concurrent requests") if all NORMALS_YEARS requests
    are fired at once — verified 2026-07-13, 5 of 10 years were rejected. The
    semaphore throttles the fan-out and we retry the 429s; fetch_normals() then
    REFUSES to build a normal out of too few years rather than silently averaging
    two years and calling it climate.
    """
    lat, lon = point
    start, end = window
    try:
        s = start.replace(year=year)
        e = end.replace(year=year)
    except ValueError:
        return None  # Feb 29 in a common year — legitimately skippable
    params = {
        "latitude": lat,
        "longitude": lon,
        # Trap 3 again: the bill is variables x days, so a caller that needs only
        # temperature must not pay for five. NEVER precipitation_probability_max here.
        "daily": ",".join(daily or _COMMON_DAILY),
        "timezone": "auto",
        "wind_speed_unit": "ms",
        "start_date": s.isoformat(),
        "end_date": e.isoformat(),
    }
    async with sem:
        for attempt in range(4):
            try:
                r = await client.get(ARCHIVE_URL, params=params)
                if r.status_code == 429:
                    await asyncio.sleep(0.4 * (attempt + 1))
                    continue
                r.raise_for_status()
                return r.json().get("daily")
            except httpx.HTTPError:
                await asyncio.sleep(0.4 * (attempt + 1))
    return None


# The two variables a climate anchor needs, and nothing else — see _CLIMATE_COST.
_CLIMATE_DAILY = ["temperature_2m_max", "temperature_2m_min"]


async def fetch_climate_anchors(lat: float, lon: float) -> dict:
    """The home climate the warmth scale is measured against (user, 2026-08-30).

    Twelve monthly MIDPOINTS — the mid point of each month's average range, which
    is the user's own definition — plus the three anchors the scale hangs on:

        cold  the coldest month's midpoint   -> warmth 5, the warmest garment owned
        avg   the mean of the twelve         -> warmth 3
        hot   the warmest month's midpoint   -> warmth 1

    Why a midpoint rather than a mean of daily means: a month is dressed for by the
    range it spans, and the midpoint of the average low and the average high is the
    number a person recognises as "what that month is like". It is also the only
    definition that stays stable when a station reports lows and highs but no mean.

    COST: NORMALS_YEARS whole years at two variables. Open-Meteo bills variables x
    days (trap 3), so this is the most expensive call the server makes — which is
    why it runs once per HOME and the phone caches the answer, rather than once per
    morning. Fanned out per year all the same, for the 429 reason in _archive_year.
    """
    this_year = dt.date.today().year
    years = range(this_year - NORMALS_YEARS, this_year)
    window = (dt.date(2000, 1, 1), dt.date(2000, 12, 31))

    sem = asyncio.Semaphore(NORMALS_CONCURRENCY)
    async with httpx.AsyncClient(timeout=60) as client:
        results = await asyncio.gather(
            *[_archive_year(client, sem, (lat, lon), window, y, _CLIMATE_DAILY) for y in years]
        )
    usable = [d for d in results if d and d.get("time")]
    # Same refusal as fetch_normals: two years is not a climate. A wrong anchor here
    # is not a wrong forecast, it is a wardrobe scale that is wrong every day.
    if len(usable) < NORMALS_MIN_YEARS:
        raise ValueError(f"only {len(usable)}/{NORMALS_YEARS} archive years available (need {NORMALS_MIN_YEARS})")

    # month -> the daily highs and lows of every year, pooled
    his: dict[int, list[float]] = {m: [] for m in range(1, 13)}
    los: dict[int, list[float]] = {m: [] for m in range(1, 13)}
    for d in usable:
        for i, day in enumerate(d["time"]):
            m = int(day[5:7])
            hi = d["temperature_2m_max"][i]
            lo = d["temperature_2m_min"][i]
            if hi is not None:
                his[m].append(hi)
            if lo is not None:
                los[m].append(lo)
    # Every month, or none. A gap would put the coldest month's anchor on whichever
    # month happened to survive, and nothing downstream could tell.
    if any(not his[m] or not los[m] for m in range(1, 13)):
        missing = [m for m in range(1, 13) if not his[m] or not los[m]]
        raise ValueError(f"archive returned no usable days for month(s) {missing}")

    months = [round((statistics.mean(his[m]) + statistics.mean(los[m])) / 2, 1) for m in range(1, 13)]
    return {
        "months": months,
        # Each month's normal [low, high]: the seasonal closet judges a garment at the
        # hour it is worn, as the daily outfit does (season.py, 2026-11-18).
        "normals": [[round(statistics.mean(los[m]), 1), round(statistics.mean(his[m]), 1)]
                    for m in range(1, 13)],
        "cold": round(min(months), 1),
        "avg": round(statistics.mean(months), 1),
        "hot": round(max(months), 1),
        "years": len(usable),
    }


async def fetch_normals(lat: float, lon: float, start: str, end: str) -> dict:
    """ "Typical for this window" — the same calendar days averaged over the last
    NORMALS_YEARS. For trips beyond the forecast horizon.

    Fans out one small request per year (10 billed calls) rather than one long
    span (~261 billed calls) — see trap 3.
    """
    s = dt.date.fromisoformat(start)
    e = dt.date.fromisoformat(end)
    this_year = dt.date.today().year
    years = range(this_year - NORMALS_YEARS, this_year)

    sem = asyncio.Semaphore(NORMALS_CONCURRENCY)
    async with httpx.AsyncClient(timeout=30) as client:
        results = await asyncio.gather(*[_archive_year(client, sem, (lat, lon), (s, e), y) for y in years])
    usable = [d for d in results if d and d.get("time")]
    # An average of two years is not a climate normal. Fail loudly rather than
    # dress the user for noise while the badge claims "typical for March".
    if len(usable) < NORMALS_MIN_YEARS:
        raise ValueError(f"only {len(usable)}/{NORMALS_YEARS} archive years available (need {NORMALS_MIN_YEARS})")

    n = (e - s).days + 1
    days: list[dict] = []
    for i in range(n):
        los = [
            d["temperature_2m_min"][i] for d in usable if i < len(d["time"]) and d["temperature_2m_min"][i] is not None
        ]
        his = [
            d["temperature_2m_max"][i] for d in usable if i < len(d["time"]) and d["temperature_2m_max"][i] is not None
        ]
        prc = [
            d["precipitation_sum"][i] for d in usable if i < len(d["time"]) and d["precipitation_sum"][i] is not None
        ]
        wnd = [
            d["wind_speed_10m_max"][i] for d in usable if i < len(d["time"]) and d["wind_speed_10m_max"][i] is not None
        ]
        cds = [d["weather_code"][i] for d in usable if i < len(d["time"]) and d["weather_code"][i] is not None]
        if not los or not his:
            continue
        # Rain "probability" for a normals day = the share of past years in which
        # this calendar day was actually wet. Honest, and it is what you pack for.
        wet_frac = round(100 * sum(1 for p in prc if p >= WET_DAY_MM) / len(prc)) if prc else 0
        days.append(
            _day(
                date=(s + dt.timedelta(days=i)).isoformat(),
                code=statistics.mode(cds) if cds else 0,  # the modal sky, not the mean
                lo=statistics.mean(los),
                hi=statistics.mean(his),
                rain=wet_frac,
                wind=statistics.mean(wnd) if wnd else 0,
            )
        )
    if not days:
        raise ValueError("archive returned no usable days")

    # Fill the summary before composing the result. Mutating it through
    # out["summary"] made mypy widen the literal's value type to the join of
    # str/list/dict, i.e. Collection[Any], which is not indexable-assignable.
    summary = _summarize(days, "normals", None)
    # The means understate what you must pack for: a 3.8C mean low with a -2.4C
    # coldest year is a winter-coat trip. Carry the extremes so the prompt can.
    summary["yearsUsed"] = len(usable)
    summary["loMinEver"] = round(min(v for d in usable for v in d["temperature_2m_min"] if v is not None))
    summary["hiMaxEver"] = round(max(v for d in usable for v in d["temperature_2m_max"] if v is not None))
    return {"mode": "normals", "days": days, "summary": summary}


async def fetch_weather(lat: float, lon: float, day: int = 0) -> dict:
    """day: 0 = today (morning-push default), 1 = tomorrow."""
    params = {
        "latitude": lat,
        "longitude": lon,
        "daily": ",".join(
            [
                "temperature_2m_max",
                "temperature_2m_min",
                "apparent_temperature_max",
                "apparent_temperature_min",
                "precipitation_probability_max",
                "wind_speed_10m_max",
                "weather_code",
            ]
        ),
        "hourly": "temperature_2m,apparent_temperature",
        "timezone": "auto",
        "forecast_days": 2,
        "wind_speed_unit": "ms",
    }
    async with httpx.AsyncClient(timeout=15) as client:
        r = await client.get(BASE_URL, params=params)
        r.raise_for_status()
        d = r.json()

    i = day
    daily = d["daily"]
    date = daily["time"][i]
    code = daily["weather_code"][i]

    # hourly temps for morning(8)/midday(13)/evening(19) at this date, local tz
    htime = d["hourly"]["time"]
    htemp = d["hourly"]["temperature_2m"]

    def hour_temp(h: int):
        key = f"{date}T{h:02d}:00"
        try:
            idx = htime.index(key)
        except ValueError:
            return None
        v = htemp[idx]
        return round(v) if v is not None else None

    hfeel = d["hourly"].get("apparent_temperature") or []
    hours = []
    for h in range(PLAN_FROM, 24):
        key = f"{date}T{h:02d}:00"
        if key in htime:
            k = htime.index(key)
            air = htemp[k]
            feel = hfeel[k] if k < len(hfeel) else None
            if air is not None:
                hours.append([h, round(air, 1), round(feel, 1) if feel is not None else None])

    lo = round(daily["temperature_2m_min"][i])
    hi = round(daily["temperature_2m_max"][i])
    emoji, desc = WMO.get(code, ("🌡️", "—"))

    return {
        "date": date,
        "timezone": d.get("timezone"),
        "code": code,
        "emoji": emoji,
        "desc": desc,
        "lo": lo,
        "hi": hi,
        "swing": hi - lo,
        "feelsLo": round(daily["apparent_temperature_min"][i]),
        "feelsHi": round(daily["apparent_temperature_max"][i]),
        "rain": daily["precipitation_probability_max"][i] or 0,
        "wind": round(daily["wind_speed_10m_max"][i]),
        "morning": hour_temp(8),
        "midday": hour_temp(13),
        "evening": hour_temp(19),
        "isSnow": code in SNOW_CODES,
        "isRain": code in RAIN_CODES,
        "hours": hours,
    }


# The day an outfit is dressed for (user, 2026-10-10): "feels like temperature
# between 8am and 7pm, unless there is an event in our calendar" — then until the
# event ends. JS twin: planWindow() in app/www/index.html.
PLAN_FROM, PLAN_UNTIL = 8, 19
# How far feels-like may move an hour away from the air temperature. The warmth
# scale is measured against monthly AIR temperatures, so an unbounded feels-like
# would move a windy city's whole wardrobe a level; and a gusty or sunny hour is a
# short walk, not the day.
FEELS_COLDER, FEELS_WARMER = 4.0, 3.0


def felt(air: float, feel: float | None) -> float:
    """One hour as the outfit is planned for it: feels-like, within the bounds."""
    if feel is None:
        return air
    return air + max(-FEELS_COLDER, min(FEELS_WARMER, feel - air))


def with_plan(w: dict, out_until: int | None = None) -> dict:
    """The weather with the planning window added: planLo (coldest felt hour,
    which decides warm enough) and planHi (warmest, which decides too warm), over
    08:00 to 19:00 or to the end of an evening event. A day without hourly data
    (an older fetch, a test) is returned unchanged and keeps the morning basis."""
    until = out_until if out_until and out_until > PLAN_UNTIL else PLAN_UNTIL
    felt_hours = [felt(air, feel) for h, air, feel in w.get("hours") or [] if PLAN_FROM <= h <= min(23, until)]
    if not felt_hours:
        return w
    return {**w, "planLo": round(min(felt_hours), 1), "planHi": round(max(felt_hours), 1), "planUntil": until}


# The backup (user, 2026-12-01): Open-Meteo first, MET Norway when it fails — it
# answered every request with 503 "The service is overloaded" that morning. Both
# failing raises Open-Meteo's error, which the endpoints turn into 503 as before.
# fetch_weather / fetch_range are looked up at call time, so a test that replaces
# them still drives these.
# How long Open-Meteo gets before the backup is asked. It answers in well under a
# second, and refused fast when overloaded; a HANG would otherwise spend its own 15 s
# timeout and leave the backup no time inside the app's 30 s (pre-push gate).
PRIMARY_S = 8


async def forecast(lat: float, lon: float, day: int = 0, tz: str | None = None) -> dict:
    """One day's weather from whichever provider answers. tz: the phone's IANA zone,
    which only the backup needs (MET Norway speaks UTC)."""
    try:
        w = await asyncio.wait_for(fetch_weather(lat, lon, day), PRIMARY_S)
    except Exception as first:
        import metno
        try:
            return await metno.fetch_day(lat, lon, day, tz)
        except Exception:
            raise first from None
    return {**w, "provider": w.get("provider", "open-meteo")}


async def forecast_range(lat: float, lon: float, start: str, end: str, tz: str | None = None) -> dict:
    """A trip window from whichever provider answers. tz: the DESTINATION's zone, from
    the phone's geocoder; without it the backup reads local days off the longitude."""
    # No PRIMARY_S here: packing waits 120 s on the phone, and a trip past MET's ~9.5
    # days has no backup at all, so Open-Meteo keeps its own 20 s (pre-push gate).
    try:
        wx = await fetch_range(lat, lon, start, end)
    except Exception as first:
        import metno
        try:
            return await metno.fetch_range(lat, lon, start, end, tz)
        except Exception:
            raise first from None
    return {**wx, "provider": wx.get("provider", "open-meteo")}
