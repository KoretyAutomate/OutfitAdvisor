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
    # Four days, three planned: the fourth may be the cold one (Codex review).
    pack = pack_of(*CLOSET)
    tripplan.dress_mornings(DAYS, NEEDS, CLOSET, pack, ([], "man", 4))
    assert {COAT["id"], PUFFER["id"]} <= {p["id"] for p in pack}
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
    # The text written before says so, rather than still listing the coat left home.
    assert d["packing_text"].startswith("• One coat for this trip:"), d["packing_text"]


def test_out_of_time_the_morning_already_dressed_is_kept(monkeypatch):
    """Only the first search finishes: the interview morning it dressed is still
    planned, and with no coat trial finished no coat is taken off the list (Codex
    review, 2026-12-27)."""
    real, calls = tripplan._dress, []

    def once(*a, **k):
        calls.append(1)
        return real(*a, **k) if len(calls) == 1 else None
    monkeypatch.setattr(tripplan, "_dress", once)
    pack = pack_of(OXFORD, BLUE, KNIT, BLAZER, PUFFER, WOOL, DERBY)
    out = tripplan.dress_mornings(DAYS, NEEDS, CLOSET, pack, ([], "man", 3))
    assert [d["for"] for d in out] == [["an interview"]], out
    ids = {p["id"] for p in pack}
    assert PUFFER["id"] in ids and out[0]["picks"]["outer"] in ids, pack


def test_the_packed_coat_stays_when_the_chosen_one_never_reaches_the_suitcase(monkeypatch):
    """The coat-choosing search picks a coat from home, but the planned mornings end
    up wearing none: the packed coat is not taken out, or the trip has no coat."""
    real, calls = tripplan._dress, []

    def coatless(*a, **k):
        calls.append(1)
        o = real(*a, **k)
        if len(calls) > 1 and o is not None:
            o.picks["outer"] = None
        return o
    monkeypatch.setattr(tripplan, "_dress", coatless)
    pack = pack_of(OXFORD, BLUE, KNIT, BLAZER, PUFFER, WOOL, DERBY)
    tripplan.dress_mornings(DAYS, NEEDS, CLOSET, pack, ([], "man", 3))
    assert PUFFER["id"] in {p["id"] for p in pack}


def test_the_one_coat_suits_every_planned_morning():
    """A dry first day and a snowy second: the waterproof coat covers both; the plain
    one the dry day would pick does not (Codex review, 2026-12-27)."""
    from test_trip_plan import day
    parka = g(212, "outer", "navy waterproof wool coat", "coat", 5, waterproof=True)
    closet = [OXFORD, BLUE, KNIT, COAT, parka, WOOL, CHINOS, DERBY,
              g(213, "footwear", "black waterproof boots", "boots", 4, waterproof=True)]
    days = [day("2027-01-11", -2, 4),
            {**day("2027-01-12", 0, 4, rain=80, code=73), "isSnow": True, "desc": "Snow"}]
    pack = pack_of(*closet)
    out = tripplan.dress_mornings(days, [need(3, "office"), need(3, "office")], closet, pack, ([], "man", 2))
    assert {d["picks"]["outer"] for d in out} == {parka["id"]}, [d["picks"]["outer"] for d in out]
    assert COAT["id"] not in {p["id"] for p in pack}


def test_a_fallback_morning_wears_the_chosen_coat(monkeypatch):
    """The coat trials finish, then time runs out: the mornings served are the winning
    coat's own, so none wears a coat taken off the list (Codex review, 2026-12-27)."""
    real, calls = tripplan._dress, []
    trials = 1 + 2 * len(NEEDS)      # the favourite's morning, then each coat on each morning

    def then_out(*a, **k):
        calls.append(1)
        return real(*a, **k) if len(calls) <= trials else None
    monkeypatch.setattr(tripplan, "_dress", then_out)
    pack = pack_of(*CLOSET)
    out = tripplan.dress_mornings(DAYS, NEEDS, CLOSET, pack, ([], "man", 3))
    ids = {p["id"] for p in pack}
    assert out and all(d["picks"]["outer"] in ids for d in out if d["picks"]["outer"]), (out, ids)
    assert len(coats(out)) == 1


def test_no_coat_trial_in_time_leaves_the_suitcase_alone(monkeypatch):
    monkeypatch.setattr(tripplan, "_dress", lambda *a, **k: None)
    pack = pack_of(*CLOSET)
    assert tripplan.dress_mornings(DAYS, NEEDS, CLOSET, pack, ([], "man", 3)) == []
    assert {COAT["id"], PUFFER["id"]} <= {p["id"] for p in pack}


def test_a_cold_day_keeps_the_overcoat_a_mild_office_day_would_not_choose():
    """0-6C casual, then 10-16C office: the light jacket suits the second day only,
    the overcoat both; leaving a coat off a mild day is no fault (Codex review)."""
    from test_trip_plan import day
    jacket = g(214, "outer", "navy light jacket", "jacket", 3)
    closet = [OXFORD, BLUE, TEE, KNIT, COAT, jacket, CHINOS, SNEAK, DERBY]
    days = [day("2027-03-01", 0, 6), day("2027-03-02", 10, 16)]
    pack = pack_of(*closet)
    out = tripplan.dress_mornings(days, [need(2, ""), need(3, "office")], closet, pack, ([], "man", 2))
    assert out[0]["picks"]["outer"] == COAT["id"], out[0]["picks"]
    assert jacket["id"] not in {p["id"] for p in pack}


def test_the_trip_coat_leaves_room_for_a_sweater_on_board():
    """A flight after a mild office day, and their rule keeps the sweater off the navy
    coat: the grey coat, which allows it, is the trip's (Codex review, 2026-12-27)."""
    from test_trip_plan import day
    grey = g(215, "outer", "grey wool overcoat", "coat", 5, colors=["grey"])
    ban = {"kind": "avoid_pair", "a": {"type": "sweater"}, "b": {"type": "coat", "color": "navy"}}
    closet = [OXFORD, BLUE, TEE, KNIT, COAT, grey, CHINOS, DERBY]
    days = [day("2027-03-01", 10, 16), day("2027-03-02", 6, 12)]
    pack = pack_of(*closet)
    out = tripplan.dress_mornings(days, [need(3, "office"), need(2, "", ("travel",), True)], closet, pack,
                                  ([ban], "man", 2))
    assert out[1]["picks"]["mid"] == KNIT["id"] and out[1]["picks"]["outer"] == grey["id"], out[1]["picks"]


def test_trial_mornings_rotate_and_the_coat_is_packed_once(monkeypatch):
    """Served after time runs out, the trial's mornings still change tops; a model's
    qty 2 for the coat becomes one (Codex review, 2026-12-27)."""
    real, calls = tripplan._dress, []
    trials = 1 + 2 * len(NEEDS)

    def then_out(*a, **k):
        calls.append(1)
        return real(*a, **k) if len(calls) <= trials else None
    monkeypatch.setattr(tripplan, "_dress", then_out)
    pack = [{**p, "qty": 2 if p["id"] in (COAT["id"], PUFFER["id"]) else 1} for p in pack_of(*CLOSET)]
    flat = [need(2, ""), need(2, ""), need(2, "")]
    out = tripplan.dress_mornings(DAYS, flat, CLOSET, pack, ([], "man", 3))
    bases = [d["picks"]["base"] for d in out]
    assert len(out) == 3 and all(a != b for a, b in zip(bases, bases[1:], strict=False)), bases
    assert [p["qty"] for p in pack if p["id"] in coats(out)] == [1], pack
