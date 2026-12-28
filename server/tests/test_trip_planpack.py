"""The list agrees with the pictured mornings (user, 2026-12-28: "What's been recommended
in picture vs selected are different"). Fictional data."""
import json

from test_trip_plan import CLOSET, _body, api, need, pack_of
from test_trip_plan import CHINOS, COAT, KNIT, OXFORD, SNEAK, TEE, g

import llm
import planpack
import tripplan

UNDER = {"id": "itm-00000301", "category": "inner", "label": "grey undershirt", "type": "undershirt"}
SOCKS = {"id": "itm-00000303", "category": "footwear", "label": "navy wool socks", "type": "socks"}
SCARF = {"id": "itm-00000302", "category": "neck", "label": "plaid wool scarf", "type": "scarf"}


def by_id(*extra):
    return {i["id"]: i for i in [*CLOSET, UNDER, SOCKS, SCARF, *extra]}


def morning(date, picks, why=("travel",)):
    return {"date": date, "travel": False, "for": list(why), "picks": picks}


PLAN = [morning("d1", {"base": TEE["id"], "bottoms": CHINOS["id"], "footwear": SNEAK["id"], "outer": COAT["id"]}),
        morning("d2", {"inner": UNDER["id"], "base": OXFORD["id"], "mid": KNIT["id"], "bottoms": CHINOS["id"],
                       "footwear": SNEAK["id"], "outer": COAT["id"]}, ("an interview", "a dinner out"))]


def test_a_garment_no_morning_wears_stays_home_and_the_text_says_so():
    from test_trip_plan import BLUE, CARGO
    pack = pack_of(TEE, OXFORD, BLUE, KNIT, CHINOS, CARGO, SNEAK, COAT)
    old = "• Tops: the light blue dress shirt\n• Cargo for the flight\n\nTip: layer the blue shirt"
    text = planpack.match(PLAN, pack, old, by_id())
    assert [p["id"] for p in pack] == [i["id"] for i in (TEE, OXFORD, KNIT, CHINOS, SNEAK, COAT)]
    # The model's bullets and tip named what is now at home: none of it stays.
    assert text == ("• Packed to match the 2 mornings pictured.\n"
                    f"• Left at home, worn on none of them: {BLUE['label']}, {CARGO['label']}."), text


def test_what_is_worn_says_for_which_days_and_counts_once():
    pack = [{**p, "qty": 2} for p in pack_of(TEE, OXFORD, KNIT, CHINOS, SNEAK, COAT)]
    text = planpack.match(PLAN, pack, "• bullets", by_id())
    why = {p["id"]: (p["why"], p["qty"]) for p in pack}
    assert why[OXFORD["id"]] == ("for an interview and a dinner out", 1)
    assert why[TEE["id"]] == ("for travel", 1)
    assert why[CHINOS["id"]] == ("for travel and an interview and a dinner out", 1)   # worn twice, one pair
    assert text == "• Packed to match the 2 mornings pictured.", "nothing left home, no tip"
    assert planpack.match(PLAN, pack, None, by_id()) is None and planpack.match(PLAN, pack, "", by_id()) == ""


def test_a_top_worn_on_two_mornings_packs_a_clean_copy_for_each():
    tees = {**TEE, "availableCount": 4}
    plan = [*PLAN, morning("d3", {"base": TEE["id"], "bottoms": CHINOS["id"], "footwear": SNEAK["id"]})]
    pack = [{**p, "qty": 4} for p in pack_of(TEE, OXFORD, KNIT, CHINOS, SNEAK, COAT)]
    planpack.match(plan, pack, "x", by_id(tees))
    qty = {p["id"]: p["qty"] for p in pack}
    assert qty[TEE["id"]] == 2 and qty[OXFORD["id"]] == 1 and qty[CHINOS["id"]] == 1, qty
    # Only as many as are owned: one tee, worn twice, is one (it is washed or worn again).
    planpack.match(plan, pack, "x", by_id({**TEE, "availableCount": 1}))
    assert {p["id"]: p["qty"] for p in pack}[TEE["id"]] == 1
    # A count gone to nothing since (all in the wash) still packs the one pictured.
    planpack.match(plan, pack, "x", by_id({**TEE, "availableCount": 0}))
    assert {p["id"]: p["qty"] for p in pack}[TEE["id"]] == 1


def test_a_shirt_filed_as_a_mid_layer_worn_as_the_top_packs_a_copy_a_morning():
    shirt = {**OXFORD, "category": "mid", "roles": ["base", "mid", "outer"], "availableCount": 3}
    plan = [morning(f"d{k}", {"base": shirt["id"], "bottoms": CHINOS["id"]}) for k in range(3)]
    pack = [{**pack_of(OXFORD)[0], "category": "mid", "qty": 3}, *pack_of(CHINOS)]
    planpack.match(plan, pack, "x", by_id(shirt))
    assert {p["id"]: p["qty"] for p in pack} == {OXFORD["id"]: 3, CHINOS["id"]: 1}
    # The same shirt worn open over a tee, as a layer: one is enough.
    plan = [morning(f"d{k}", {"base": TEE["id"], "mid": shirt["id"], "bottoms": CHINOS["id"]}) for k in range(3)]
    pack = [{**pack_of(OXFORD)[0], "category": "mid", "qty": 3}, *pack_of(TEE, CHINOS)]
    planpack.match(plan, pack, "x", by_id(shirt))
    assert {p["id"]: p["qty"] for p in pack}[OXFORD["id"]] == 1


def test_a_top_pictured_more_often_than_owned_is_said_to_be_worn_again():
    """One tee, pictured on two mornings: one packs, and the text says so — the shortfall
    check counts the wardrobe, not the plan, and stays quiet (Codex review)."""
    plan = [*PLAN, morning("d3", {"base": TEE["id"], "bottoms": CHINOS["id"], "footwear": SNEAK["id"]})]
    pack = pack_of(TEE, OXFORD, KNIT, CHINOS, SNEAK, COAT)
    text = planpack.match(plan, pack, "x", by_id({**TEE, "availableCount": 1}))
    assert f"• {TEE['label']} is pictured on 2 mornings and you have 1: wear it again or wash it." in text, text
    # Owned twice: two pack, nothing to say.
    pack = pack_of(TEE, OXFORD, KNIT, CHINOS, SNEAK, COAT)
    text = planpack.match(plan, pack, "x", by_id({**TEE, "availableCount": 2}))
    assert "wear it again" not in text, text


def test_underwear_socks_and_accessories_stay_as_the_list_has_them():
    pack = [*pack_of(TEE, OXFORD, KNIT, CHINOS, SNEAK, COAT), {**pack_of(UNDER)[0], "qty": 3},
            {**pack_of(SOCKS)[0], "qty": 4}, *pack_of(SCARF)]
    text = planpack.match(PLAN, pack, "x", by_id())
    # Worn on a morning, the undershirts are still counted by the trip and keep their reason;
    # socks file under footwear but are never pictured (Codex review).
    kept = {p["id"]: (p["qty"], p["why"]) for p in pack}
    assert kept[UNDER["id"]] == (3, "x") and kept[SCARF["id"]] == (1, "x") and kept[SOCKS["id"]] == (4, "x")
    assert "Left at home" not in text, text


def test_only_a_trip_planned_whole_from_a_forecast_is_matched():
    one = ("forecast", ("smart",))
    named = [need(2, "", ("travel",), True), need(4, "office", ("an interview", "a dinner out"))]
    assert planpack.covers(PLAN, named, (*one, 2)) and planpack.covers(PLAN, named, (*one, 1))
    assert not planpack.covers(PLAN, named, (*one, 3)), "a day without a picture still needs its clothes"
    assert not planpack.covers([], [], (*one, 0)) and not planpack.covers([], [], (*one, 2))
    assert not planpack.covers(PLAN, named, one), "no length given: nothing is known to be whole"
    # Typical weather: the mornings are average days, the list packs for the extremes (Codex review).
    assert not planpack.covers(PLAN, named, ("normals", ("smart",), 2))


def test_two_styles_match_only_when_every_morning_says_what_it_is_for():
    two = ("forecast", ("active", "smart"), 2)
    # A morning with no event wears the first style only; the list packs for both (Codex review).
    assert not planpack.covers(PLAN, [need(1, "", ()), need(1, "", ())], two)
    assert not planpack.covers(PLAN, [need(2, "", ("travel",), True), need(1, "", ())], two)
    # The user's trip: travel, an interview and a dinner, travel — each day named.
    assert planpack.covers(PLAN, [need(2, "", ("travel",), True), need(4, "office", ("an interview",))], two)
    # The same style twice is one style.
    assert planpack.covers(PLAN, [need(1, "", ()), need(1, "", ())], ("forecast", ("smart", "smart"), 2))


def test_mornings_leave_a_longer_trips_list_alone():
    pack = pack_of(*CLOSET)
    from test_trip_coat import NEEDS
    from test_trip_plan import DAYS
    budget = (float("inf"), "t", ("forecast", ("smart",)))
    plan, _ = tripplan.mornings(DAYS, NEEDS, CLOSET, pack, ([], "man", 5), budget)
    assert len(plan) == 3 and {p["id"] for p in pack} >= {i["id"] for i in CLOSET if i["category"] == "base"}


def test_through_packing_every_shown_garment_is_pictured_and_every_picture_packed(monkeypatch):
    client = api.__wrapped__(monkeypatch)

    socks = g(304, "footwear", "navy wool socks", "socks", 2, count=4)
    closet = [*CLOSET, socks]

    async def pack_everything(messages, max_tokens, timeout=45, **kw):
        ids = [{"id": f"p{k + 1}", "qty": 1, "why": "x"} for k in range(len(closet))]
        return json.dumps({"pack": ids, "gaps": [], "bullets": ["All of it"], "tip": "x"})
    monkeypatch.setattr(llm, "_chat", pack_everything)
    d = client.post("/packing", json=_body(closet=closet)).json()
    assert len(d["plan"]) == 3, d["plan"]
    pictured = {v for x in d["plan"] for v in x["picks"].values() if v}
    shown = {p["id"] for p in d["pack"] if p["category"] in planpack.SHOWN and p["id"] != socks["id"]}
    assert shown == {v for v in pictured if v in {i["id"] for i in CLOSET}}, (shown, pictured)
    assert socks["id"] in {p["id"] for p in d["pack"]}, "socks are never pictured, and still pack"
    assert "• Packed to match the 3 mornings pictured." in d["packing_text"], d["packing_text"]
    assert "All of it" not in d["packing_text"] and "Added from your closet" not in d["packing_text"]


def test_through_packing_a_typical_weather_trip_keeps_its_list(monkeypatch):
    """Past the forecast's reach the mornings are average days; the extremes' coat stays (Codex review)."""
    import app as srv
    client = api.__wrapped__(monkeypatch)
    forecast = srv.weather.forecast_range

    async def normals(*a, **k):
        w = await forecast(*a, **k)
        return {**w, "summary": {**w["summary"], "mode": "normals", "yearsUsed": 10}}
    monkeypatch.setattr(srv.weather, "forecast_range", normals)

    async def pack_everything(messages, max_tokens, timeout=45, **kw):
        ids = [{"id": f"p{k + 1}", "qty": 1, "why": "x"} for k in range(len(CLOSET))]
        return json.dumps({"pack": ids, "gaps": [], "bullets": ["All of it"], "tip": "x"})
    monkeypatch.setattr(llm, "_chat", pack_everything)
    d = client.post("/packing", json=_body()).json()
    assert len(d["plan"]) == 3 and d["forecast"]["summary"]["mode"] == "normals"
    pictured = {v for x in d["plan"] for v in x["picks"].values() if v}
    assert {p["id"] for p in d["pack"]} - pictured, "garments no morning wears stay on a normals list"
    assert "mornings pictured" not in d["packing_text"] and "All of it" in d["packing_text"]


def test_a_coat_no_warm_morning_wears_is_not_named_as_the_trips_coat():
    """Two coats packed for a warm trip: the one-coat rule keeps one, the match takes it off as
    no morning wears it, and the coat line must not still name it (Codex review)."""
    from test_trip_plan import COAT2, DAYS, day
    warm = [day(d["date"], 25, 29) for d in DAYS]
    needs = [need(2, "", ("travel",), True), need(4, "office", ("an interview",)), need(2, "", ("travel",), True)]
    pack = pack_of(*CLOSET)
    budget = (float("inf"), "t", ("forecast", ("smart",)))
    plan, text = tripplan.mornings(warm, needs, CLOSET, pack, ([], "man", 3), budget)
    worn = {v for x in plan for v in x["picks"].values() if v}
    assert len(plan) == 3 and not worn & {COAT["id"], COAT2["id"]}, "a warm trip wears no coat"
    assert not {COAT["id"], COAT2["id"]} & {p["id"] for p in pack}
    assert "One coat for this trip" not in text, text


def test_through_packing_a_two_style_holiday_without_events_keeps_its_list(monkeypatch):
    client = api.__wrapped__(monkeypatch)

    async def pack_everything(messages, max_tokens, timeout=45, **kw):
        ids = [{"id": f"p{k + 1}", "qty": 1, "why": "x"} for k in range(len(CLOSET))]
        return json.dumps({"pack": ids, "gaps": [], "bullets": ["All of it"], "tip": "x"})
    monkeypatch.setattr(llm, "_chat", pack_everything)
    body = _body(type="vacation", styles=["casual", "smart"], occasions=[], travelKm=5)
    d = client.post("/packing", json=body).json()
    assert len(d["plan"]) == 3, d["plan"]
    assert "mornings pictured" not in d["packing_text"] and "All of it" in d["packing_text"]
