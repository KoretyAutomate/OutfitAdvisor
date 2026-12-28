"""The list agrees with the pictured mornings (user, 2026-12-28: "What's been recommended
in picture vs selected are different"). Fictional data."""
import json

from test_trip_plan import CLOSET, _body, api, pack_of
from test_trip_plan import CHINOS, COAT, KNIT, OXFORD, SNEAK, TEE

import llm
import planpack
import tripplan

SOCKS = {"id": "itm-00000301", "category": "inner", "label": "grey undershirt"}   # only what the list holds
SCARF = {"id": "itm-00000302", "category": "neck", "label": "plaid wool scarf"}


def morning(date, picks, why=("travel",)):
    return {"date": date, "travel": False, "for": list(why), "picks": picks}


PLAN = [morning("d1", {"base": TEE["id"], "bottoms": CHINOS["id"], "footwear": SNEAK["id"], "outer": COAT["id"]}),
        morning("d2", {"inner": SOCKS["id"], "base": OXFORD["id"], "mid": KNIT["id"], "bottoms": CHINOS["id"],
                       "footwear": SNEAK["id"], "outer": COAT["id"]}, ("an interview", "a dinner out"))]


def test_a_garment_no_morning_wears_stays_home_and_the_text_says_so():
    from test_trip_plan import BLUE, CARGO
    pack = pack_of(TEE, OXFORD, BLUE, KNIT, CHINOS, CARGO, SNEAK, COAT)
    text = planpack.match(PLAN, pack, "• Tops: the light blue dress shirt\n• Cargo for the flight\n\nTip: layer the blue shirt")
    assert [p["id"] for p in pack] == [i["id"] for i in (TEE, OXFORD, KNIT, CHINOS, SNEAK, COAT)]
    # The model's bullets and tip named what is now at home: none of it stays.
    assert text == ("• Packed to match the 2 mornings pictured.\n"
                    f"• Left at home, worn on none of them: {BLUE['label']}, {CARGO['label']}."), text


def test_what_is_worn_says_for_which_days_and_counts_once():
    pack = [{**p, "qty": 2} for p in pack_of(TEE, OXFORD, KNIT, CHINOS, SNEAK, COAT)]
    text = planpack.match(PLAN, pack, "• bullets")
    why = {p["id"]: (p["why"], p["qty"]) for p in pack}
    assert why[OXFORD["id"]] == ("for an interview and a dinner out", 1)
    assert why[TEE["id"]] == ("for travel", 1)
    assert why[CHINOS["id"]] == ("for travel and an interview and a dinner out", 1)   # worn twice, one pair
    assert text == "• Packed to match the 2 mornings pictured.", "nothing left home, no tip"
    assert planpack.match(PLAN, pack, None) is None and planpack.match(PLAN, pack, "") == ""


def test_underwear_and_accessories_stay_as_the_list_has_them():
    pack = [*pack_of(TEE, OXFORD, KNIT, CHINOS, SNEAK, COAT), {**pack_of(SOCKS)[0], "qty": 3}, *pack_of(SCARF)]
    planpack.match(PLAN, pack, "x")
    # Worn on a morning, the undershirts are still counted by the trip and keep their reason.
    kept = {p["id"]: (p["qty"], p["why"]) for p in pack}
    assert kept[SOCKS["id"]] == (3, "x") and kept[SCARF["id"]] == (1, "x")


def test_only_a_trip_planned_whole_is_matched():
    assert planpack.covers(PLAN, 2) and planpack.covers(PLAN, 1)
    assert not planpack.covers(PLAN, 3), "a day without a picture still needs its clothes"
    assert not planpack.covers([], 0) and not planpack.covers([], 2)


def test_mornings_leave_a_longer_trips_list_alone():
    pack = pack_of(*CLOSET)
    from test_trip_coat import NEEDS
    from test_trip_plan import DAYS
    plan, _ = tripplan.mornings(DAYS, NEEDS, CLOSET, pack, ([], "man", 5), (float("inf"), "t"))
    assert len(plan) == 3 and {p["id"] for p in pack} >= {i["id"] for i in CLOSET if i["category"] == "base"}


def test_through_packing_every_shown_garment_is_pictured_and_every_picture_packed(monkeypatch):
    client = api.__wrapped__(monkeypatch)

    async def pack_everything(messages, max_tokens, timeout=45, **kw):
        ids = [{"id": f"p{k + 1}", "qty": 1, "why": "x"} for k in range(len(CLOSET))]
        return json.dumps({"pack": ids, "gaps": [], "bullets": ["All of it"], "tip": "x"})
    monkeypatch.setattr(llm, "_chat", pack_everything)
    d = client.post("/packing", json=_body()).json()
    assert len(d["plan"]) == 3, d["plan"]
    pictured = {v for x in d["plan"] for v in x["picks"].values() if v}
    shown = {p["id"] for p in d["pack"] if p["category"] in planpack.SHOWN}
    assert shown == {v for v in pictured if v in {i["id"] for i in CLOSET}}, (shown, pictured)
    assert "• Packed to match the 3 mornings pictured." in d["packing_text"], d["packing_text"]
    assert "All of it" not in d["packing_text"] and "Added from your closet" not in d["packing_text"]
