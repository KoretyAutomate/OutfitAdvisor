"""A backup forecast (user, 2026-12-01: "it's telling me I can't reach the server",
then "work on the backup"). Open-Meteo answered every request with 503 "The service
is overloaded"; MET Norway now answers when it fails, in the same shape."""
import datetime as dt
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

import app as srv
import llm
import metno
import weather
from schemas import AdviceRequest

TOKYO = ZoneInfo("Asia/Tokyo")
NY = ZoneInfo("America/New_York")
ANCH = {"warmthScale": "home", "warmthAnchors": [0.7, 12.9, 25.6]}
TEE = {"id": "itm-00000010", "label": "tee", "category": "base", "group": "tops", "type": "t_shirt",
       "roles": ["base"], "colors": ["white"], "warmth": 1, "formality": ["casual"], "waterproof": False,
       "availableCount": 3, **ANCH}
CHINOS = {"id": "itm-00000001", "label": "chinos", "category": "bottoms", "group": "bottoms", "type": "chinos",
          "roles": ["bottoms"], "colors": ["navy"], "warmth": 2, "formality": ["casual"], "waterproof": False,
          "availableCount": 2, **ANCH}


def day(**kw):
    """An Open-Meteo-shaped day, as weather.fetch_weather returns."""
    return {"date": "2026-12-01", "timezone": "UTC", "code": 3, "emoji": "☁", "desc": "Overcast",
            "lo": 10, "hi": 20, "swing": 10, "feelsLo": 8, "feelsHi": 25, "rain": 0, "wind": 9,
            "morning": 14, "midday": 20, "evening": 15, "isSnow": False, "isRain": False,
            "hours": [[8, 14.0, 12.0], [13, 20.0, 19.0], [19, 15.0, 13.0]], **kw}


def _iso(t: dt.datetime) -> str:
    return t.astimezone(dt.UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def series(hourly_h=60, six_until_h=9 * 24, symbol=lambda t: "cloudy", pop=None, start_h=0):
    """A MET Norway timeseries starting this UTC hour: hourly, then 6-hourly at the
    UTC synoptic hours, as the live API is. Air = the TOKYO local hour, so a test can
    read which local day and hour each value landed on."""
    now = dt.datetime.now(dt.UTC).replace(minute=0, second=0, microsecond=0)
    out, t = [], now + dt.timedelta(hours=start_h)
    while t < now + dt.timedelta(hours=six_until_h):
        local = t.astimezone(TOKYO)
        hourly = t < now + dt.timedelta(hours=hourly_h)
        air = float(local.hour)
        nxt = {"summary": {"symbol_code": symbol(local)}, "details": {}}
        if pop is not None:
            nxt["details"]["probability_of_precipitation"] = pop
        data = {"instant": {"details": {"air_temperature": air, "apparent_air_temperature": air - 2,
                                        "wind_speed": 3.0}}}
        if hourly:
            data["next_1_hours"] = nxt
            data["next_6_hours"] = {"summary": nxt["summary"], "details": {}}
        else:
            data["next_6_hours"] = {"summary": nxt["summary"],
                                    "details": {"air_temperature_min": air - 5, "air_temperature_max": air + 5}}
        out.append({"time": _iso(t), "data": data})
        if hourly:
            t += dt.timedelta(hours=1)
        else:
            t += dt.timedelta(hours=6 - t.hour % 6 if t.hour % 6 else 6)
    return out


@pytest.fixture
def fake_met(monkeypatch):
    holder = {"ts": series()}

    async def fake_series(lat, lon):
        holder["coords"] = (lat, lon)
        return holder["ts"]
    monkeypatch.setattr(metno, "_series", fake_series)
    return holder


def run(coro):
    import asyncio
    return asyncio.run(coro)


# ── the zone local days are read in ─────────────────────────────────────────────

def test_the_phones_zone_is_used_when_it_is_real():
    z, name = metno.zone("America/New_York", 139.7)
    assert name == "America/New_York" and z == ZoneInfo("America/New_York")


@pytest.mark.parametrize("bad", [None, "", "Mars/Base", "../../etc/passwd", "x" * 80, "UTC; rm -rf"])
def test_no_usable_zone_falls_back_to_the_longitude(bad):
    assert metno.zone(bad, 139.7)[1] == "UTC+9"
    assert metno.zone(bad, -74.0)[1] == "UTC-5"


def test_the_longitude_offset_stays_on_the_clock():
    assert metno.zone(None, -180)[1] == "UTC-12"
    assert metno.zone(None, 180)[1] == "UTC+12"
    assert metno.zone(None, 7.4)[1] == "UTC+0" and metno.zone(None, 7.6)[1] == "UTC+1"


# ── MET symbols as WMO codes ───────────────────────────────────────────────────

def test_symbols_map_to_wmo_codes():
    assert metno.wmo("partlycloudy_night") == 2
    assert metno.wmo("clearsky_polartwilight") == 0
    assert metno.wmo("heavyrain") == 65
    assert metno.wmo("lightrainshowersandthunder_day") == 95
    assert metno.wmo("snow") in weather.SNOW_CODES
    assert metno.wmo("heavysnowshowers_day") in weather.SNOW_CODES


def test_sleet_is_wet_not_snow():
    for s in ("sleet", "lightsleetshowers_day", "heavysleet"):
        assert metno.wmo(s) in weather.RAIN_CODES and metno.wmo(s) not in weather.SNOW_CODES


def test_an_unknown_symbol_is_skipped_not_guessed():
    assert metno.wmo("volcanicash") is None and metno.wmo(None) is None and metno.wmo("") is None


# ── one day, in the Open-Meteo shape ───────────────────────────────────────────

def test_tomorrow_is_the_wearers_local_day(fake_met):
    d = run(metno.fetch_day(35.68, 139.69, 1, "Asia/Tokyo"))
    tomorrow = (dt.datetime.now(TOKYO).date() + dt.timedelta(days=1)).isoformat()
    assert d["date"] == tomorrow and d["timezone"] == "Asia/Tokyo" and d["provider"] == "met.no"
    # Air is the Tokyo hour: a whole local day is 0..23, nothing from either side.
    assert (d["lo"], d["hi"], d["swing"]) == (0, 23, 23)
    assert (d["feelsLo"], d["feelsHi"]) == (-2, 21)
    assert (d["morning"], d["midday"], d["evening"]) == (8, 13, 19)
    assert d["hours"] == [[h, float(h), float(h - 2)] for h in range(weather.PLAN_FROM, 24)]
    assert d["wind"] == 3


def test_the_same_series_in_another_zone_is_another_day():
    """UTC read as Tokyo vs as New York: 08:00 is a different record — 14 hours apart
    in winter, 13 in summer, so the expected hour is worked out, not assumed."""
    async def go():
        import unittest.mock as m
        with m.patch.object(metno, "_series", new=m.AsyncMock(return_value=series())):
            a = await metno.fetch_day(0, 0, 1, "Asia/Tokyo")
            b = await metno.fetch_day(0, 0, 1, "America/New_York")
        return a, b
    a, b = run(go())
    assert a["morning"] == 8
    ny8 = dt.datetime.combine(dt.datetime.now(NY).date() + dt.timedelta(days=1), dt.time(8), NY)
    assert b["morning"] == ny8.astimezone(TOKYO).hour, "New York's 08:00, read off the Tokyo-hour fixture"


def test_the_days_sky_is_its_most_severe_hour(fake_met):
    fake_met["ts"] = series(symbol=lambda t: "heavyrain" if t.hour == 15 else "partlycloudy_day")
    d = run(metno.fetch_day(0, 0, 1, "Asia/Tokyo"))
    assert d["code"] == 65 and d["isRain"] is True and d["desc"] == "Heavy rain"


def test_rain_probability_where_met_gives_one(fake_met):
    fake_met["ts"] = series(pop=70.4)
    assert run(metno.fetch_day(0, 0, 1, "Asia/Tokyo"))["rain"] == 70


def test_no_probability_is_zero_and_the_symbol_carries_the_wet(fake_met):
    fake_met["ts"] = series(symbol=lambda t: "lightrain")
    d = run(metno.fetch_day(0, 0, 1, "Asia/Tokyo"))
    assert d["rain"] == 0 and d["isRain"] is True


def test_today_is_the_rest_of_the_day(fake_met):
    d = run(metno.fetch_day(0, 0, 0, "Asia/Tokyo"))
    hour = dt.datetime.now(TOKYO).hour
    assert d["date"] == dt.datetime.now(TOKYO).date().isoformat()
    assert d["lo"] == hour, "the hours already gone are not in the series"
    assert all(h >= max(hour, weather.PLAN_FROM) for h, _, _ in d["hours"])


def test_a_day_the_series_does_not_reach_is_an_error(fake_met):
    fake_met["ts"] = series(start_h=72)
    with pytest.raises(ValueError):
        run(metno.fetch_day(0, 0, 1, "Asia/Tokyo"))


def test_coordinates_go_out_at_four_decimals(monkeypatch):
    seen = {}

    class Client:
        def __init__(self, **kw):
            seen["headers"] = kw.get("headers")

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def get(self, url, params):
            seen["params"] = params

            class R:
                def raise_for_status(self):
                    pass

                def json(self):
                    return {"properties": {"timeseries": series()}}
            return R()
    monkeypatch.setattr(metno.httpx, "AsyncClient", Client)
    run(metno.fetch_day(35.681236789, 139.767125123, 1, "Asia/Tokyo"))
    assert seen["params"] == {"lat": 35.6812, "lon": 139.7671}
    ua = seen["headers"]["User-Agent"]
    assert ua == metno.USER_AGENT and "@" not in ua, "an identifying agent, with no personal details"


# ── a trip window ──────────────────────────────────────────────────────────────

def _local(days: int) -> str:
    return (dt.datetime.now(TOKYO).date() + dt.timedelta(days=days)).isoformat()


def test_a_window_is_the_trip_shape_with_six_hour_extremes(fake_met):
    r = run(metno.fetch_range(35.68, 139.69, _local(1), _local(6)))
    assert r["mode"] == "forecast" and r["provider"] == "met.no" and len(r["days"]) == 6
    assert r["summary"]["timezone"] == "UTC+9", "no phone zone for a destination: the longitude"
    far = r["days"][-1]
    # 6-hourly at 18/00/06/12 UTC = 03/09/15/21 Tokyo. The blocks from 03, 09 and 15
    # end inside the day and count (03's min is 3-5); the 21:00 block runs past
    # midnight, so only its instant counts — 21, not 21+5.
    assert (far["lo"], far["hi"]) == (-2, 21)
    assert set(far) >= {"date", "code", "emoji", "desc", "lo", "hi", "rain", "wind", "isSnow", "isRain"}


def test_a_window_past_the_series_fails_rather_than_pack_half(fake_met):
    with pytest.raises(ValueError):
        run(metno.fetch_range(0, 139.69, _local(1), _local(12)))


def test_a_last_day_the_series_only_starts_is_not_that_days_weather(fake_met):
    # End the series a few hours into a Tokyo day: that day has a record or two.
    start = dt.datetime.combine(dt.datetime.now(TOKYO).date() + dt.timedelta(days=7), dt.time(7), TOKYO)
    now = dt.datetime.now(dt.UTC)
    fake_met["ts"] = series(six_until_h=(start - now).total_seconds() / 3600)
    last = start.date().isoformat()
    assert any(dt.datetime.fromisoformat(e["time"].replace("Z", "+00:00")).astimezone(TOKYO).date().isoformat() == last
               for e in fake_met["ts"]), "the fixture does reach into that day"
    with pytest.raises(ValueError):
        run(metno.fetch_range(0, 139.69, _local(1), last))


# ── Open-Meteo first, MET Norway when it fails ─────────────────────────────────

class Down(Exception):
    pass


def test_open_meteo_answers_and_met_is_never_asked(monkeypatch):
    async def om(lat, lon, d):
        return day()

    async def met(*a):
        raise AssertionError("asked the backup while the primary answered")
    monkeypatch.setattr(weather, "fetch_weather", om)
    monkeypatch.setattr(metno, "fetch_day", met)
    assert run(weather.forecast(1, 2, 0, "Asia/Tokyo"))["provider"] == "open-meteo"


def test_open_meteo_down_met_answers_with_the_phones_zone(monkeypatch):
    seen = {}

    async def om(lat, lon, d):
        raise Down("503 overloaded")

    async def met(lat, lon, d, tz):
        seen["args"] = (lat, lon, d, tz)
        return day(provider="met.no")
    monkeypatch.setattr(weather, "fetch_weather", om)
    monkeypatch.setattr(metno, "fetch_day", met)
    assert run(weather.forecast(1, 2, 1, "Asia/Tokyo"))["provider"] == "met.no"
    assert seen["args"] == (1, 2, 1, "Asia/Tokyo")


def test_both_down_raises_the_first_error(monkeypatch):
    first = Down("open-meteo")

    async def om(*a):
        raise first

    async def met(*a):
        raise ValueError("met.no")
    monkeypatch.setattr(weather, "fetch_weather", om)
    monkeypatch.setattr(metno, "fetch_day", met)
    with pytest.raises(Down) as e:
        run(weather.forecast(1, 2))
    assert e.value is first


def test_a_trip_falls_back_too(monkeypatch):
    async def om(*a):
        raise Down()

    seen = {}

    async def met(lat, lon, s, e, tz=None):
        seen["tz"] = tz
        return {"mode": "forecast", "days": [], "summary": {}, "provider": "met.no"}
    monkeypatch.setattr(weather, "fetch_range", om)
    monkeypatch.setattr(metno, "fetch_range", met)
    assert run(weather.forecast_range(1, 2, "2026-12-02", "2026-12-03", "Pacific/Apia"))["provider"] == "met.no"
    assert seen["tz"] == "Pacific/Apia", "the destination's own zone reaches the backup"
    monkeypatch.setattr(metno, "fetch_range", om)
    with pytest.raises(Down):
        run(weather.forecast_range(1, 2, "2026-12-02", "2026-12-03"))


# ── the endpoints ──────────────────────────────────────────────────────────────

@pytest.fixture
def api(monkeypatch):
    seen = {}

    async def om(*a):
        raise Down()

    async def met(lat, lon, d, tz):
        seen["tz"] = tz
        return day(provider="met.no")

    async def no_model(*a, **kw):
        return None
    monkeypatch.setattr(srv.weather, "fetch_weather", om)
    monkeypatch.setattr(metno, "fetch_day", met)
    monkeypatch.setattr(llm, "_chat", no_model)
    c = TestClient(srv.app)
    c.seen = seen
    return c


def test_advice_survives_open_meteo_being_down(api):
    r = api.post("/advice", json={"lat": 40.3, "lon": -74.6, "tz": "America/New_York"})
    assert r.status_code == 200
    assert r.json()["weather"]["provider"] == "met.no" and r.json()["outfit"]
    assert api.seen["tz"] == "America/New_York"


def test_a_malformed_zone_is_dropped_not_refused(api):
    r = api.post("/advice", json={"lat": 40.3, "lon": -74.6, "tz": "../../etc; drop"})
    assert r.status_code == 200 and api.seen["tz"] is None
    for bad in (123, "", "x" * 80, None):
        assert AdviceRequest(lat=0, lon=0, tz=bad).tz is None
    assert AdviceRequest(lat=0, lon=0, tz="America/Argentina/Buenos_Aires").tz == "America/Argentina/Buenos_Aires"


def test_both_providers_down_is_still_weather_unavailable(api, monkeypatch):
    async def met(*a):
        raise ValueError()
    monkeypatch.setattr(metno, "fetch_day", met)
    r = api.post("/advice", json={"lat": 40.3, "lon": -74.6})
    assert r.status_code == 503 and r.json()["detail"] == "weather unavailable"


def test_packing_survives_open_meteo_being_down(monkeypatch):
    async def om(*a):
        raise Down()

    seen = {}

    async def met(lat, lon, start, end, tz=None):
        seen["tz"] = tz
        d0 = dt.date.fromisoformat(start)
        n = (dt.date.fromisoformat(end) - d0).days + 1
        days = [{"date": (d0 + dt.timedelta(days=i)).isoformat(), "lo": 9, "hi": 14, "desc": "Cloudy", "rain": 0,
                 "wind": 3, "code": 3, "emoji": "☁️", "isSnow": False, "isRain": False} for i in range(n)]
        return {"mode": "forecast", "days": days, "provider": "met.no",
                "summary": weather._summarize(days, "forecast", "UTC+9")}

    async def no_model(*a, **kw):
        return None
    monkeypatch.setattr(srv.weather, "fetch_range", om)
    monkeypatch.setattr(metno, "fetch_range", met)
    monkeypatch.setattr(llm, "_chat", no_model)
    today = dt.date.today()
    r = TestClient(srv.app).post("/packing", json={
        "lat": 35.68, "lon": 139.77, "start": (today + dt.timedelta(days=2)).isoformat(),
        "end": (today + dt.timedelta(days=4)).isoformat(), "closet": [TEE, CHINOS], "tz": "Asia/Tokyo"})
    assert r.status_code == 200 and r.json()["trip"]["nDays"] == 3
    assert seen["tz"] == "Asia/Tokyo"


def test_a_hanging_primary_leaves_the_backup_its_turn(monkeypatch):
    """Open-Meteo hanging, not refusing: it gets PRIMARY_S, then MET Norway answers —
    inside the app's 30 s, not after Open-Meteo's own 15 s timeout (pre-push gate)."""
    import asyncio

    async def hang(*a):
        await asyncio.sleep(5)
        return day()

    async def met_day(lat, lon, d, tz):
        return day(provider="met.no")

    async def met_range(lat, lon, s, e, tz=None):
        return {"mode": "forecast", "days": [], "summary": {}, "provider": "met.no"}
    monkeypatch.setattr(weather, "PRIMARY_S", 0.05)
    monkeypatch.setattr(weather, "fetch_weather", hang)
    monkeypatch.setattr(weather, "fetch_range", hang)
    monkeypatch.setattr(metno, "fetch_day", met_day)
    monkeypatch.setattr(metno, "fetch_range", met_range)
    assert run(weather.forecast(1, 2))["provider"] == "met.no"


def test_a_slow_primary_still_packs_a_long_trip(monkeypatch):
    """Packing waits 120 s on the phone and a trip past MET's horizon has no backup:
    Open-Meteo keeps its own timeout there, never the advice deadline (pre-push gate)."""
    import asyncio

    async def slow(*a):
        await asyncio.sleep(0.2)
        return {"mode": "forecast", "days": [], "summary": {}}

    async def met_range(*a):
        raise ValueError("met.no does not cover the whole window")
    monkeypatch.setattr(weather, "PRIMARY_S", 0.05)
    monkeypatch.setattr(weather, "fetch_range", slow)
    monkeypatch.setattr(metno, "fetch_range", met_range)
    assert run(weather.forecast_range(1, 2, "2026-12-02", "2026-12-20"))["provider"] == "open-meteo"


def test_both_deadlines_fit_the_apps_wait():
    assert weather.PRIMARY_S + metno.TIMEOUT_S < 30, "app/www/index.html waits 30 s without a closet"


def test_snow_with_thunder_is_still_snow():
    """isSnow drives the snow-gear rules; thunder only changes the words (pre-push gate)."""
    for s in ("snowandthunder", "heavysnowshowersandthunder_day", "lightsnowandthunder"):
        assert metno.wmo(s) in weather.SNOW_CODES, s
    for s in ("rainandthunder", "lightsleetandthunder", "heavyrainshowersandthunder_night"):
        assert metno.wmo(s) == metno.THUNDER_WMO and metno.wmo(s) in weather.RAIN_CODES, s


def test_a_snowy_thunderstorm_day_keeps_its_snow(fake_met):
    fake_met["ts"] = series(symbol=lambda t: "heavysnowshowersandthunder_day" if t.hour == 12 else "cloudy")
    assert run(metno.fetch_day(0, 0, 1, "Asia/Tokyo"))["isSnow"] is True


def test_the_backup_endpoint_is_configurable(monkeypatch):
    import importlib
    monkeypatch.setenv("OA_METNO_URL", "https://example.invalid/forecast")
    try:
        assert importlib.reload(metno).URL == "https://example.invalid/forecast"
    finally:
        monkeypatch.delenv("OA_METNO_URL")
        importlib.reload(metno)
    assert metno.URL == "https://api.met.no/weatherapi/locationforecast/2.0/complete"


def test_rain_without_a_probability_says_so(fake_met):
    fake_met["ts"] = series(symbol=lambda t: "heavyrain")
    d = run(metno.fetch_day(0, 0, 1, "Asia/Tokyo"))
    assert d["rain"] == 0 and d["rainKnown"] is False and d["isRain"] is True
    r = run(metno.fetch_range(0, 139.69, _local(1), _local(2)))
    assert all(x["rainKnown"] is False for x in r["days"])
    fake_met["ts"] = series(pop=40)
    assert run(metno.fetch_day(0, 0, 1, "Asia/Tokyo"))["rainKnown"] is True
    assert all(x["rainKnown"] for x in run(metno.fetch_range(0, 139.69, _local(1), _local(2)))["days"])


def test_a_dateline_destination_reads_its_own_day():
    """Apia's longitude says UTC-11; Pacific/Apia is UTC+13 — a whole day apart, which
    is why the phone sends the geocoder's zone (pre-push gate)."""
    assert metno.zone(None, -171.8)[1] == "UTC-11"
    z, name = metno.zone("Pacific/Apia", -171.8)
    assert name == "Pacific/Apia" and dt.datetime(2026, 12, 1, 12, tzinfo=dt.UTC).astimezone(z).day == 2


def test_snow_then_showers_is_still_a_snow_day(fake_met):
    """The day's code names its most severe hour (81, showers); isSnow comes from every
    hour, or the snow-gear rules never see the morning's snow (pre-push gate)."""
    fake_met["ts"] = series(symbol=lambda t: "snow" if t.hour < 10 else "rainshowers_day")
    d = run(metno.fetch_day(0, 0, 1, "Asia/Tokyo"))
    assert d["code"] == 81 and d["isSnow"] is True and d["isRain"] is True
    r = run(metno.fetch_range(0, 139.69, _local(1), _local(2)))
    assert all(x["isSnow"] for x in r["days"]) and r["summary"]["isSnow"] is True


def test_no_probability_is_never_written_as_zero_percent():
    import engine
    import packlist
    w = weather.with_plan(day(rain=0, rainKnown=False, isRain=True, desc="Heavy rain", code=65, swing=4, lo=10, hi=14))
    prompt = llm.build_prompt(w, "man", "casual")
    assert "rain 0%" not in prompt and "(0%)" not in prompt and "chance not given" in prompt
    tip = engine.recommend(w, "man", "casual")["tip"]
    assert tip.startswith("Rain likely") and "0%" not in tip, tip
    assert engine.rain_pct(day(rain=70)) == "70%", "a known probability is still a percentage"
    d0 = {"date": "2026-12-02", "lo": 9, "hi": 14, "desc": "Heavy rain", "rain": 0, "rainKnown": False,
          "wind": 3, "code": 65, "emoji": "🌧️", "isSnow": False, "isRain": True}
    summary = weather._summarize([d0], "forecast", "UTC+9")
    p = packlist._pack_prompt(([d0], summary), packlist.Trip("man", ("casual",), "vacation"), [TEE])
    assert "2026-12-02: 9C-14C, heavy rain, rain chance not given" in p and "rain 0%" not in p


def test_mets_own_spellings_of_thundersnow_stay_snow():
    """MET's legend has "lightssnowshowersandthunder" — a double s (pre-push gate)."""
    assert metno.wmo("lightssnowshowersandthunder_day") in weather.SNOW_CODES
    assert metno.wmo("lightssleetshowersandthunder_night") == metno.THUNDER_WMO


def test_a_slow_drip_from_met_is_cut_off_whole(monkeypatch):
    import asyncio

    async def drip(lat, lon):
        await asyncio.sleep(5)
        return series()
    monkeypatch.setattr(metno, "TIMEOUT_S", 0.05)
    monkeypatch.setattr(metno, "_fetch_series", drip)
    with pytest.raises(asyncio.TimeoutError):
        run(metno.fetch_day(0, 0, 1, "Asia/Tokyo"))
