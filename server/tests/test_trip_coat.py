"""One coat for a short trip (user, 2026-12-27: "Multiple Outer doesn't make sense as
well. We should limit to one outer for this kind of short trip"). Fictional data."""
from test_trip_plan import BLAZER, BLUE, CHINOS, COAT, DAYS, DERBY, KNIT, OXFORD, SNEAK, TEE, WOOL, g, need, pack_of

import check
import tripplan

PUFFER = g(210, "outer", "blue hooded puffer jacket", "puffer", 5)
CLOSET = [OXFORD, BLUE, TEE, KNIT, BLAZER, COAT, PUFFER, CHINOS, WOOL, SNEAK, DERBY]
NEEDS = [need(2, "", ("travel",), True), need(4, "office", ("an interview",)), need(2, "", ("travel",), True)]


def coats(picks: list[dict]) -> set:
    by_id = {i["id"]: i for i in CLOSET}
    return {d["picks"]["outer"] for d in picks if d["picks"]["outer"] and check.is_coat(by_id[d["picks"]["outer"]])}


def test_a_short_trip_wears_one_coat_and_packs_only_it():
    pack = pack_of(*CLOSET)
    out = tripplan.dress_mornings(DAYS, NEEDS, CLOSET, pack, ([], "man", 3))
    worn = coats(out)
    assert len(worn) == 1, worn
    packed = [p["id"] for p in pack if p["id"] in (COAT["id"], PUFFER["id"])]
    assert packed == list(worn), packed
    # Chosen by the interview, the most demanding morning: the wool overcoat, not the puffer.
    assert worn == {COAT["id"]}, worn


def test_a_long_trip_may_take_more_than_one():
    pack = pack_of(*CLOSET)
    tripplan.dress_mornings(DAYS, NEEDS, CLOSET, pack, ([], "man", 14))
    assert {COAT["id"], PUFFER["id"]} <= {p["id"] for p in pack}, "nothing taken off a long trip's list"
    # An older caller without the length: unchanged.
    pack = pack_of(*CLOSET)
    tripplan.dress_mornings(DAYS, NEEDS, CLOSET, pack, ([], "man"))
    assert {COAT["id"], PUFFER["id"]} <= {p["id"] for p in pack}


def test_a_cardigan_is_not_a_coat_and_stays():
    cardi = g(211, "outer", "grey wool cardigan", "cardigan", 3, group="tops", roles=["mid", "outer"])
    closet = [*CLOSET, cardi]
    pack = pack_of(*closet)
    tripplan.dress_mornings(DAYS, NEEDS, closet, pack, ([], "man", 3))
    assert cardi["id"] in {p["id"] for p in pack}


def test_the_packing_request_carries_the_trip_length_to_the_one_coat_rule(monkeypatch):
    """Through /packing: a three-day trip with two coats owned plans and packs one."""
    from test_trip_plan import CLOSET as FIXTURE
    from test_trip_plan import _body, api
    import json

    import llm
    client = api.__wrapped__(monkeypatch)
    closet = [*FIXTURE, PUFFER]

    async def pack_everything(messages, max_tokens, timeout=45, **kw):
        ids = [{"id": f"p{k + 1}", "qty": 1, "why": "x"} for k in range(len(closet))]
        return json.dumps({"pack": ids, "gaps": [], "bullets": ["All of it"], "tip": "x"})
    monkeypatch.setattr(llm, "_chat", pack_everything)
    d = client.post("/packing", json=_body(closet=closet)).json()
    by_id = {i["id"]: i for i in closet}
    worn = {x["picks"]["outer"] for x in d["plan"] if x["picks"]["outer"] and check.is_coat(by_id[x["picks"]["outer"]])}
    packed = {p["id"] for p in d["pack"] if check.is_coat(by_id.get(p["id"]) or {})}
    assert len(worn) == 1 and packed == worn, (worn, packed)
