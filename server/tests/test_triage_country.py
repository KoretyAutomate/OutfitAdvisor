"""/triage names the destination's COUNTRY as well as its city (2026-12-23).

"Tokyo" alone also names villages in Papua New Guinea and Nepal, so the phone's
ambiguity gate sent a 90%-certain flight to Tokyo back to the user to confirm by
hand. The model knows which Tokyo it meant; the phone now asks the geocoder for
"Tokyo, Japan" first. The country ends up after a comma in a PUBLIC query string,
so it is checked as strictly as the city.
"""
import asyncio
import json

import llm


def _triage(monkeypatch, reply: dict) -> dict | None:
    seen = {}

    async def fake_chat(messages, max_tokens, timeout=45, **kw):
        seen["prompt"] = messages[0]["content"]
        return json.dumps(reply)

    monkeypatch.setattr(llm, "_chat", fake_chat)
    out = asyncio.run(llm.triage_event(
        "Sky Air XX100: New York (JFK) → Tokyo Haneda (HND)",
        "John F. Kennedy International Airport (JFK), Terminal 4", 1, "2027-03-01", "2027-03-02"))
    if out is not None:
        out["_prompt"] = seen["prompt"]
    return out


BASE = {"isTrip": True, "city": "Tokyo", "type": "business", "confidence": 0.9, "reason": "flight"}


def test_the_country_is_returned(monkeypatch):
    out = _triage(monkeypatch, {**BASE, "country": "Japan"})
    assert out["city"] == "Tokyo" and out["country"] == "Japan"


def test_the_prompt_asks_for_the_country_and_the_arrival_city(monkeypatch):
    p = _triage(monkeypatch, {**BASE, "country": "Japan"})["_prompt"]
    assert '"country"' in p
    assert "ARRIVES" in p, "a flight's destination is where it lands, not the departure airport"


def test_a_missing_or_unusable_country_is_none_and_the_city_survives(monkeypatch):
    for bad in (None, "", 3, "12", "Japan, Osaka", "Japan`", "x" * 80):
        out = _triage(monkeypatch, {**BASE, "country": bad})
        assert out["city"] == "Tokyo", bad
        assert out["country"] is None or ("," not in out["country"] and len(out["country"]) <= 40), bad
    assert _triage(monkeypatch, {**BASE, "country": "Japan, Osaka"})["country"] is None
    assert _triage(monkeypatch, {**BASE, "country": "12"})["country"] is None


def test_no_city_means_no_country(monkeypatch):
    """A country on its own would let the phone geocode a whole nation."""
    out = _triage(monkeypatch, {**BASE, "city": None, "country": "Japan"})
    assert out["city"] is None and out["country"] is None


def test_real_country_names_pass():
    assert llm._country("Côte d'Ivoire") == "Côte d'Ivoire"
    assert llm._country("United States") == "United States"
    assert llm._country("U.S.A.") == "U.S.A."
