"""A trip's first mornings, dressed by the daily advisor for what each day is (2026-12-26).

User, on a Tokyo plan: "What kind of recommendation is this?" The same polo three
mornings, a mandarin shirt over it, cargo trousers on a business trip. And: "Check if
it's reading job interview associated with an office tour and a dinner." It was not.
Pinned here: what a day is for (day_needs), and the mornings themselves
(dress_mornings) — from the suitcase, rotated, held to the daily check and their
rules, dressed up for an interview, with the closet asked only where the suitcase
falls short. All data fictional.
"""
import datetime as dt

import pytest
from fastapi.testclient import TestClient

import app as srv
import llm
import tripplan
from schemas import ClosetItem

ANCH = {"warmthScale": "home", "warmthAnchors": [0.7, 12.9, 25.6]}
GROUP = {"inner": "underwear", "base": "tops", "mid": "tops", "outer": "outerwear", "bottoms": "bottoms",
         "footwear": "footwear", "belt": "accessories"}


def g(n, cat, label, typ, warmth=3, count=1, **kw):
    """A closet item as the phone sends it, normalized as the server reads it."""
    raw = {"id": f"itm-{n:08d}", "label": label, "category": cat, "group": kw.pop("group", GROUP[cat]),
           "type": typ, "colors": kw.pop("colors", ["navy"]), "warmth": warmth, "formality": [],
           "count": count, "availableCount": count, **ANCH, **kw}
    return ClosetItem(**raw).model_dump()


def day(date, lo=4, hi=10, rain=10, code=1):
    return {"date": date, "lo": lo, "hi": hi, "desc": "Clear", "rain": rain, "wind": 3, "code": code,
            "emoji": "x", "isSnow": False, "isRain": False}


DAYS = [day("2027-01-11"), day("2027-01-12"), day("2027-01-13")]
OXFORD = g(1, "base", "white oxford shirt", "shirt", 2)
BLUE = g(2, "base", "light blue dress shirt", "shirt", 2)
TEE = g(3, "base", "grey t-shirt", "t_shirt", 1)
KNIT = g(4, "mid", "navy merino sweater", "sweater", 3)
BLAZER = g(5, "mid", "charcoal wool blazer", "blazer", 3, group="outerwear")
COAT = g(6, "outer", "navy wool overcoat", "coat", 5)
COAT2 = g(7, "outer", "grey duffle coat", "coat", 5)
CHINOS = g(8, "bottoms", "navy chinos", "trousers", 3)
WOOL = g(9, "bottoms", "grey wool trousers", "trousers", 4)
CARGO = g(10, "bottoms", "brown cargo pants", "trousers", 3)
SNEAK = g(11, "footwear", "white leather sneakers", "sneakers", 2)
DERBY = g(12, "footwear", "black leather derby shoes", "dress_shoes", 2)
CLOSET = [OXFORD, BLUE, TEE, KNIT, BLAZER, COAT, COAT2, CHINOS, WOOL, CARGO, SNEAK, DERBY]


def pack_of(*items):
    return [{"id": i["id"], "category": i["category"], "label": i["label"], "qty": 1, "why": "x"} for i in items]


def need(level=3, occ="office", why=(), travel=False):
    return tripplan.Need(level, occ, tuple(why), travel)


def label(i):
    return next(x["label"] for x in CLOSET if x["id"] == i) if i else None


# ── what each day is for ──────────────────────────────────────────────────────

DATES = ["2027-01-11", "2027-01-12", "2027-01-13"]


def test_the_interview_day_is_dressed_for_the_interview_and_says_so():
    occ = [{"date": "2027-01-12", "kind": "dinner"}, {"date": "2027-01-12", "kind": "interview"}]
    n = tripplan.day_needs(DATES, occ, "business", ["smart", "casual"], {"2027-01-11", "2027-01-13"})
    assert n[1] == tripplan.Need(4, "office", ("an interview", "a dinner out"), False), "highest level first"
    assert n[0].travel and n[0].level == 2 and n[0].why == ("travel",)
    assert n[2].travel and n[2].why == ("travel",)


def test_an_event_on_a_travel_day_outranks_the_cabin():
    n = tripplan.day_needs(DATES, [{"date": "2027-01-11", "kind": "work"}], "business", ["smart"], {"2027-01-11"})
    assert n[0].level == 3 and n[0].why == ("meetings",) and n[0].travel


def test_a_day_without_events_takes_the_trips_register():
    assert tripplan.day_needs(DATES[:1], [], "business", ["casual"], set())[0] == need(3, "office")
    assert tripplan.day_needs(DATES[:1], [], "vacation", ["casual"], set())[0] == need(2, "")
    assert tripplan.day_needs(DATES[:1], [], "vacation", ["smart", "casual"], set())[0] == need(3, "")
    assert tripplan.day_needs(DATES[:1], [], "vacation", ["active"], set())[0] == need(1, "")


def test_occasions_off_the_trip_or_of_unknown_kinds_are_ignored():
    occ = [{"date": "2027-02-01", "kind": "interview"}, {"date": "2027-01-11", "kind": "party"}]
    assert tripplan.day_needs(DATES[:1], occ, "vacation", ["casual"], set())[0].why == ()


def test_travel_dates_are_the_first_and_last_unless_already_there():
    assert tripplan.travel_dates("2027-01-11", "2027-01-13", True, False) == {"2027-01-11", "2027-01-13"}
    assert tripplan.travel_dates("2027-01-11", "2027-01-13", True, True) == {"2027-01-13"}
    assert tripplan.travel_dates("2027-01-11", "2027-01-13", False, False) == set()


def test_the_packing_model_is_told_what_the_days_are_for():
    n = tripplan.day_needs(DATES, [{"date": "2027-01-12", "kind": "interview"}], "business", ["smart"],
                           {"2027-01-11"})
    line = tripplan.prompt_line(DATES, n)
    assert line.startswith("ON THE TRIP") and "2027-01-12: an interview — dress level 4 of 5" in line
    assert "2027-01-11" not in line, "a plain travel day is the TRAVEL DAYS line's"
    assert tripplan.prompt_line(DATES, tripplan.day_needs(DATES, [], "business", ["smart"], set())) == ""


def test_needs_for_covers_the_whole_trip_and_plans_the_first_three():
    occ = [{"date": "2027-01-16", "kind": "formal"}]
    planned, line = tripplan.needs_for(DAYS, (("2027-01-11", "2027-01-17"), "business", ["smart"]), occ,
                                       (True, False))
    assert len(planned) == 3 and planned[0].travel
    assert "2027-01-16: a formal event" in line, "an event past the planned mornings still reaches the list"


# ── the mornings ──────────────────────────────────────────────────────────────

def plan(pack, needs, closet=CLOSET, days=DAYS, rules=()):
    return tripplan.dress_mornings(days[:len(needs)], needs, closet, pack, (list(rules), "man"))


def test_tops_rotate_across_the_mornings():
    """The screenshot: one polo three days running, though four tops were packed."""
    pack = pack_of(OXFORD, BLUE, KNIT, COAT, CHINOS, SNEAK)
    p = plan(pack, [need(), need(), need()])
    tops = [d["picks"]["base"] for d in p]
    assert len(p) == 3 and tops[0] != tops[1] and tops[1] != tops[2], [label(t) for t in tops]


def test_every_morning_is_whole_and_from_the_suitcase_when_it_can_be():
    pack = pack_of(OXFORD, BLUE, KNIT, COAT, CHINOS, SNEAK)
    p = plan(pack, [need(), need(), need()])
    ids = {x["id"] for x in pack_of(OXFORD, BLUE, KNIT, COAT, CHINOS, SNEAK)}
    for d in p:
        assert d["picks"]["base"] and d["picks"]["bottoms"] and d["picks"]["footwear"], d
        assert {i for i in d["picks"].values() if i} <= ids, "nothing fetched while the suitcase has it"
    assert len(pack) == 6, "nothing added"


def test_an_interview_gets_the_blazer_trousers_and_shoes_at_its_level():
    """Packed for the weather only: the interview morning brings the blazer, the wool
    trousers and the dress shoes from the closet, and says why."""
    pack = pack_of(OXFORD, BLUE, KNIT, COAT, CHINOS, SNEAK)
    p = plan(pack, [need(2, "", ("travel",), True), need(4, "office", ("an interview", "a dinner out"))])
    iv = p[1]["picks"]
    assert (iv["mid"], iv["bottoms"], iv["footwear"]) == (BLAZER["id"], WOOL["id"], DERBY["id"]), \
        {s: label(i) for s, i in iv.items() if i}
    assert iv["base"] in (OXFORD["id"], BLUE["id"])
    added = {x["id"]: x["why"] for x in pack[6:]}
    assert added == {BLAZER["id"]: "for an interview and a dinner out", WOOL["id"]: "for an interview and a dinner out",
                     DERBY["id"]: "for an interview and a dinner out"}
    assert p[1]["for"] == ["an interview", "a dinner out"]


def test_an_interview_on_a_travel_day_is_still_dressed_for():
    """Landing at two and interviewing at half past five: the day is a travel day AND
    an interview, and the interview decides (Codex review, 2026-12-26)."""
    pack = pack_of(OXFORD, BLUE, KNIT, COAT, CHINOS, SNEAK)
    n = tripplan.day_needs(DATES[:1], [{"date": DATES[0], "kind": "interview"}], "business", ["smart"], {DATES[0]})
    assert n[0].travel and n[0].why == ("an interview",)
    iv = plan(pack, n)[0]["picks"]
    assert (iv["mid"], iv["bottoms"], iv["footwear"]) == (BLAZER["id"], WOOL["id"], DERBY["id"]), \
        {s: label(i) for s, i in iv.items() if i}


def test_an_interview_never_wears_cargo_or_sneakers_while_better_is_owned():
    pack = pack_of(OXFORD, CARGO, SNEAK, COAT, KNIT)
    iv = plan(pack, [need(4, "office", ("an interview",))])[0]["picks"]
    assert iv["bottoms"] != CARGO["id"] and iv["footwear"] != SNEAK["id"], {s: label(i) for s, i in iv.items() if i}


def test_a_travel_day_does_not_fetch_a_second_coat():
    """The suitcase dresses the cabin day: the closet is asked only where it falls short."""
    pack = pack_of(TEE, KNIT, COAT, CHINOS, SNEAK)
    p = plan(pack, [need(2, "", ("travel",), True)])
    assert p[0]["picks"]["outer"] == COAT["id"] and COAT2["id"] not in {x["id"] for x in pack}


def test_a_suitcase_without_trousers_borrows_them_rather_than_going_without():
    pack = pack_of(OXFORD, KNIT, COAT, SNEAK)
    p = plan(pack, [need()])
    assert p[0]["picks"]["bottoms"] in (CHINOS["id"], WOOL["id"], CARGO["id"])
    assert pack[-1]["why"] == "to complete a planned morning"


def test_a_blazer_filed_as_outerwear_is_still_the_interview_layer():
    """Filed under outer, worn as mid or outer: the level is judged by what it can be
    worn as, so a sweater does not take its place (Codex review, 2026-12-26)."""
    blazer_o = g(50, "outer", "charcoal wool blazer", "blazer", 3, roles=["mid", "outer"])
    closet = [OXFORD, BLUE, KNIT, blazer_o, COAT, CHINOS, WOOL, SNEAK, DERBY]
    iv = plan(pack_of(*closet), [need(4, "office", ("an interview",))], closet=closet)[0]["picks"]
    shown = {s: (i, next((x["label"] for x in closet if x["id"] == i), i)) for s, i in iv.items() if i}
    assert blazer_o["id"] in (iv["mid"], iv["outer"]) and KNIT["id"] not in iv.values(), shown


def test_a_warm_interview_can_fall_back_to_the_roles_the_level_filter_took():
    """20-25C: the level keeps the shirt only as an outer layer and the heavy knit as
    the base; the unrestricted pool, same ids, must still be tried (Codex review)."""
    shirt = g(60, "base", "white oxford shirt", "shirt", 2, roles=["base", "outer"])
    knit = g(61, "mid", "navy wool turtleneck", "turtleneck", 5, roles=["base", "mid"], level=4)
    closet = [shirt, knit, WOOL, DERBY]
    picks = plan(pack_of(*closet), [need(4, "office", ("an interview",))], closet=closet,
                 days=[day("2027-01-11", 20, 25)])[0]["picks"]
    assert picks["base"] == shirt["id"] and knit["id"] not in picks.values(), picks
    assert tripplan._distinct([[{"id": "a", "roles": ["outer"]}], [{"id": "a", "roles": ["base"]}]]) == \
        [[{"id": "a", "roles": ["outer"]}], [{"id": "a", "roles": ["base"]}]]


def test_an_interview_never_goes_out_without_trousers_or_shoes():
    """The suitcase holds trousers and shoes, but none at the interview's level: the
    level-only search finds a morning without them, and it must not win (2026-12-26:
    an interview of a shirt and a coat)."""
    pack = pack_of(OXFORD, BLAZER, COAT, CHINOS, SNEAK)
    iv = plan(pack, [need(4, "office", ("an interview",))])[0]["picks"]
    assert iv["bottoms"] and iv["footwear"], {s: label(i) for s, i in iv.items() if i}


def test_a_closet_search_keeps_the_packed_coat():
    """No knit packed for a freezing morning: the closet lends one, and the coat stays
    the one in the suitcase rather than a second from home."""
    pack = pack_of(TEE, COAT2, CHINOS, SNEAK)
    p = plan(pack, [need(2, "")], days=[day("2027-01-11", lo=-3, hi=1)])
    assert p[0]["picks"]["outer"] == COAT2["id"], {s: label(i) for s, i in p[0]["picks"].items() if i}
    assert COAT["id"] not in {x["id"] for x in pack}
    assert p[0]["picks"]["mid"] == KNIT["id"], "the knit the suitcase lacked"


def test_a_wet_morning_borrows_dry_shoes_the_suitcase_cannot_see():
    """Only mesh trainers packed for a rainy day: a search of the suitcase alone cannot
    see the boots at home and calls the trainers fine. Wet feet are judged against the
    whole closet (Codex review, 2026-12-26)."""
    mesh = g(30, "footwear", "grey mesh running trainers", "sneakers", 2, material="mesh")
    boots = g(31, "footwear", "brown leather boots", "boots", 3, waterproof=True)
    pack = pack_of(TEE, KNIT, COAT, CHINOS, mesh)
    rainy = [day("2027-01-11", lo=8, hi=12, rain=90, code=63)]
    p = plan(pack, [need(2, "")], closet=[TEE, KNIT, COAT, CHINOS, mesh, boots], days=rainy)
    assert p[0]["picks"]["footwear"] == boots["id"], {s: i for s, i in p[0]["picks"].items() if i}
    dry = plan(pack_of(TEE, KNIT, COAT, CHINOS, mesh), [need(2, "")], closet=[TEE, KNIT, COAT, CHINOS, mesh, boots],
               days=[day("2027-01-11", lo=8, hi=12, rain=5)])
    assert dry[0]["picks"]["footwear"] == mesh["id"], "a dry day keeps the packed pair"


def test_a_snowy_morning_borrows_the_boots_home_has():
    """Canvas trainers packed, snow forecast, waterproof boots at home: the suitcase's
    own search calls the trainers its best; the daily check over the whole closet does
    not (Codex review, 2026-12-26)."""
    canvas = g(32, "footwear", "white canvas trainers", "sneakers", 2, material="canvas")
    boots = g(33, "footwear", "black waterproof leather boots", "boots", 4, waterproof=True)
    # Light snow, under the wet bar: only the daily check's snow rule can see it.
    snow = [{**day("2027-01-11", lo=-3, hi=1, rain=30, code=71), "isSnow": True, "desc": "Snow"}]
    pack = pack_of(OXFORD, KNIT, COAT, WOOL, canvas)
    p = plan(pack, [need(2, "")], closet=[OXFORD, KNIT, COAT, WOOL, canvas, boots], days=snow)
    assert p[0]["picks"]["footwear"] == boots["id"], {s: i for s, i in p[0]["picks"].items() if i}


def test_a_cold_morning_borrows_the_knit_and_coat_home_has():
    """Only a shirt packed for an 8-12C day: the suitcase's own search has nothing warmer
    and calls the shirt its best; the whole closet has a knit and a coat (Codex review,
    2026-12-26)."""
    pack = pack_of(OXFORD, CHINOS, DERBY)
    p = plan(pack, [need(2, "")], closet=[OXFORD, CHINOS, DERBY, KNIT, COAT], days=[day("2027-01-11", 8, 12)])
    picks = p[0]["picks"]
    assert picks["mid"] or picks["outer"], {s: label(i) for s, i in picks.items() if i}


def test_a_formal_event_keeps_a_shirt_under_the_blazer():
    """A formal 5 where every shirt owned is a 3: the shirts are not filtered away, and a
    blazer over nothing is a morning without a top (Codex review, 2026-12-26)."""
    closet = [OXFORD, BLAZER, COAT, WOOL, DERBY, CHINOS, SNEAK]
    for lo, hi in ((4, 10), (14, 18)):
        p = plan(pack_of(*closet), [need(5, "", ("a formal event",))], closet=closet, days=[day("2027-01-11", lo, hi)])
        picks = p[0]["picks"]
        shown = {s: label(i) for s, i in picks.items() if i}
        assert picks["base"] == OXFORD["id"] and picks["mid"] == BLAZER["id"], (lo, shown)
    assert tripplan._bare({"mid": BLAZER["id"], "bottoms": WOOL["id"], "footwear": DERBY["id"]},
                          {i["id"]: i for i in closet}) == 1, "a blazer is not a top"
    assert tripplan._bare({"mid": KNIT["id"], "bottoms": WOOL["id"], "footwear": DERBY["id"]},
                          {i["id"]: i for i in [*closet, KNIT]}) == 0, "a knit worn as the top is one"


def test_a_business_morning_without_events_is_held_to_the_office():
    """No calendar entry, but a business trip: packed cargo trousers do not do while
    chinos are owned (Codex review, 2026-12-26)."""
    pack = pack_of(OXFORD, KNIT, COAT, CARGO, DERBY)
    p = plan(pack, [need(3, "office")])
    assert p[0]["picks"]["bottoms"] != CARGO["id"], {s: label(i) for s, i in p[0]["picks"].items() if i}
    assert p[0]["for"] == [], "nothing on the calendar is claimed"


def test_the_planner_never_gets_legs_the_trip_rules_out():
    """Two pairs of shorts on a -4C trip: the list drops the packed pair, and the
    planner must not wear the other (Codex review, 2026-12-26)."""
    import packing
    s1 = g(40, "bottoms", "khaki shorts", "shorts", 1)
    s2 = g(41, "bottoms", "navy shorts", "shorts", 1)
    gone = [{"id": s1["id"]}]
    kept = packing.plannable([OXFORD, s1, s2, CHINOS, SNEAK], gone, (-4, 2))
    assert [i["id"] for i in kept] == [OXFORD["id"], CHINOS["id"], SNEAK["id"]]
    assert [i["id"] for i in packing.plannable([s2], [], (18, 30))] == [s2["id"]], "a summer trip keeps them"
    assert packing.plannable([CHINOS], [{"id": CHINOS["id"]}], (10, 20)) == [], "what was left at home stays there"
    # The cold side only: warm trousers and boots on a hot trip are kept (Codex review).
    boots = g(42, "footwear", "brown leather boots", "boots", 4)
    kept = packing.plannable([TEE, WOOL, boots], [], (28, 34))
    assert [i["id"] for i in kept] == [TEE["id"], WOOL["id"], boots["id"]]
    hot = plan(pack_of(TEE, WOOL, boots), [need(2, "")], closet=kept, days=[day("2027-07-11", 28, 34)])[0]["picks"]
    assert hot["bottoms"] == WOOL["id"] and hot["footwear"] == boots["id"], hot


def test_past_the_deadline_nothing_more_is_searched():
    import time
    pack = pack_of(OXFORD, BLUE, KNIT, COAT, CHINOS, SNEAK)
    t = time.monotonic()
    out = tripplan.dress_mornings(DAYS, [need(), need(), need()], CLOSET, pack, ([], "man"), time.monotonic() - 1)
    assert out == [] and time.monotonic() - t < 1, "the phone's wait is not spent on plans"
    assert len(pack) == 6


def test_their_rules_hold_on_every_planned_morning():
    ban = {"kind": "avoid_pair", "a": {"type": "shirt"}, "b": {"type": "sneakers"}}
    pack = pack_of(OXFORD, BLUE, KNIT, COAT, CHINOS, SNEAK, DERBY)
    for d in plan(pack, [need(), need(), need()], rules=[ban]):
        assert d["picks"]["footwear"] != SNEAK["id"], d


def test_when_the_formal_shoes_cannot_go_the_nearest_level_does():
    """A formal 5 whose only level-5 shoes their rule keeps off a shirt: the derbies, a
    level short, beat the sneakers two short (Codex review, 2026-12-26)."""
    patent = g(70, "footwear", "black patent loafers", "loafers", 2, level=5)
    ban = {"kind": "avoid_pair", "a": {"type": "shirt"}, "b": {"type": "loafers"}}
    closet = [OXFORD, BLAZER, WOOL, patent, DERBY, SNEAK]
    for lo, hi in ((14, 18), (4, 10)):
        d = plan(pack_of(*closet), [need(5, "", ("a formal event",))], closet=closet,
                 days=[day("2027-01-11", lo, hi)], rules=[ban])[0]["picks"]
        assert d["footwear"] == DERBY["id"], (lo, d)


def test_a_level_5_jacket_is_found_on_a_mild_event_day():
    """The search's own target stops at 3, whose band holds no level-5 jacket; on a mild
    day it finds a jacketless outfit first. The event's level is searched too (Codex
    review, 2026-12-26)."""
    tux = g(80, "mid", "black dinner jacket", "blazer", 3, group="outerwear", level=5)
    closet = [OXFORD, tux, WOOL, DERBY]
    for lvl, why in ((4, "an interview"), (5, "a formal event")):
        d = plan(pack_of(*closet), [need(lvl, "office" if lvl == 4 else "", (why,))], closet=closet,
                 days=[day("2027-01-11", 18, 22)])[0]["picks"]
        assert d["mid"] == tux["id"] and d["base"] == OXFORD["id"], (lvl, d)


def test_a_flight_to_the_heat_keeps_a_layer_for_the_cabin():
    """28-34C on arrival, hours in a 20C cabin first: the travel morning carries the
    packed sweater; the same day at the destination does not (Codex review)."""
    shorts = g(90, "bottoms", "khaki shorts", "shorts", 1)
    closet = [TEE, KNIT, CHINOS, shorts, SNEAK]
    hot = [day("2027-07-11", 28, 34)]
    fly = plan(pack_of(*closet), [need(2, "", ("travel",), True)], closet=closet, days=hot)[0]["picks"]
    stay = plan(pack_of(*closet), [need(2, "")], closet=closet, days=hot)[0]["picks"]
    assert fly["mid"] == KNIT["id"] and stay["mid"] is None, (fly, stay)
    w = tripplan._weather(day("2027-07-11", 28, 34), travel=True)
    assert (w["planLo"], w["planHi"], w["swing"]) == (20, 34, 14), "the arrival's high stays"
    cold = tripplan._weather(day("2027-01-11", -2, 4), travel=True)
    assert cold["planLo"] == -2, "a cold low is colder than the cabin"


def test_below_the_level_counts_depth_even_where_the_whole_slot_was_let_in():
    """No shoes reach a formal 5 or a step below, so _at_level lets every pair in; the
    sandals must still read as further below than the sneakers (Codex review)."""
    sand = g(110, "footwear", "flip-flop sandals", "sandals", 1, level=1)
    canvas = g(111, "footwear", "grey canvas sneakers", "sneakers", 2, level=2)
    closet = [OXFORD, BLAZER, WOOL, sand, canvas]
    n = need(5, "", ("a formal event",))
    at = {i["id"] for i in tripplan._at_level(closet, n)}
    by_id = {i["id"]: i for i in closet}
    assert sand["id"] in at and canvas["id"] in at, "the whole slot is let in"
    outfit = {"base": OXFORD["id"], "mid": BLAZER["id"], "bottoms": WOOL["id"]}
    worse = tripplan._below({**outfit, "footwear": sand["id"]}, n, at, by_id)
    better = tripplan._below({**outfit, "footwear": canvas["id"]}, n, at, by_id)
    assert worse[0] == better[0] and worse[1] == better[1] + 1, (worse, better)


def test_the_sweater_changes_when_home_has_another():
    """One sweater packed for three cold mornings, another at home: the second comes
    along rather than the same sweater three days running (user, 2026-12-27)."""
    knit2 = g(120, "mid", "grey lambswool sweater", "sweater", 3)
    # Spare chinos and sneakers at home too: only the sweater should come (Codex review).
    chinos2 = g(121, "bottoms", "khaki chinos", "chinos", 3)
    sneak2 = g(122, "footwear", "navy leather sneakers", "sneakers", 2)
    closet = [OXFORD, BLUE, TEE, KNIT, knit2, COAT, CHINOS, SNEAK, chinos2, sneak2]
    pack = pack_of(OXFORD, BLUE, TEE, KNIT, COAT, CHINOS, SNEAK)
    before = {p["id"] for p in pack}
    mids = [d["picks"]["mid"] for d in plan(pack, [need(2, ""), need(2, ""), need(2, "")], closet=closet)]
    assert all(m for m in mids) and all(a != b for a, b in zip(mids, mids[1:], strict=False)), mids
    assert [p["id"] for p in pack if p["id"] not in before] == [knit2["id"]], "the second sweater, and only it"
    # Only one owned: it is worn again, nothing is invented.
    alone = [OXFORD, BLUE, TEE, KNIT, COAT, CHINOS, SNEAK]
    mids = [d["picks"]["mid"] for d in plan(pack_of(*alone), [need(2, "")] * 3, closet=alone)]
    assert mids == [KNIT["id"]] * 3, mids


def test_a_travel_morning_stays_warm_in_the_cabin_with_the_coat_off():
    """A mild destination: at home a T-shirt and a light jacket do; in a cold cabin
    with the jacket in the overhead bin they do not (user, 2026-12-27: "Airplanes are
    usually cold")."""
    jacket = g(130, "outer", "navy light jacket", "jacket", 3)
    closet = [OXFORD, TEE, KNIT, COAT, CHINOS, SNEAK, jacket]
    for lo, hi in ((10, 16), (18, 24)):
        mild = [day("2027-03-01", lo, hi)]
        fly = plan(pack_of(*closet), [need(2, "", ("travel",), True)], closet=closet, days=mild)[0]["picks"]
        stay = plan(pack_of(*closet), [need(2, "")], closet=closet, days=mild)[0]["picks"]
        assert fly["mid"] == KNIT["id"], (lo, fly)
        assert stay["mid"] is None, (lo, stay)
    # No sweater packed: one comes from home for the flight.
    pack = pack_of(TEE, CHINOS, SNEAK, jacket)
    plan(pack, [need(2, "", ("travel",), True)], closet=closet, days=[day("2027-03-01", 18, 24)])
    assert any(p["id"] == KNIT["id"] and p["why"] == "for travel" for p in pack), pack
    # A cardigan worn as the outer layer stays on in the cabin: no sweater fetched.
    cardi = g(131, "outer", "grey wool cardigan", "cardigan", 3, group="tops", roles=["mid", "outer"])
    pack = pack_of(TEE, CHINOS, SNEAK, cardi)
    before = {p["id"] for p in pack}
    plan(pack, [need(2, "", ("travel",), True)], closet=[*closet, cardi], days=[day("2027-03-01", 18, 24)])
    assert {p["id"] for p in pack} == before, [p["label"] for p in pack if p["id"] not in before]


def test_a_flight_to_a_hot_city_wears_the_warm_sweater_on_board():
    """24-30C on arrival and only a warm sweater owned: it is worn on board and comes
    off after landing; its heat at the destination is no fault (Codex review)."""
    heavy = g(170, "mid", "chunky wool sweater", "sweater", 4)
    closet = [TEE, heavy, CHINOS, SNEAK]
    d = plan(pack_of(*closet), [need(2, "", ("travel",), True)], closet=closet,
             days=[day("2027-07-01", 24, 30)])[0]["picks"]
    stay = plan(pack_of(*closet), [need(2, "")], closet=closet, days=[day("2027-07-01", 24, 30)])[0]["picks"]
    assert d["mid"] == heavy["id"] and stay["mid"] is None, (d, stay)


def test_a_cool_flight_gets_the_sweater_under_the_coat():
    """6-12C on arrival: the search calls a T-shirt under the coat enough and never
    offers the sweater; on board the coat comes off (Codex review, 2026-12-27)."""
    d = plan(pack_of(TEE, KNIT, COAT, CHINOS, SNEAK), [need(2, "", ("travel",), True)],
             closet=[TEE, KNIT, COAT, CHINOS, SNEAK], days=[day("2027-01-11", 6, 12)])[0]["picks"]
    assert d["mid"] == KNIT["id"] and d["outer"] == COAT["id"], d
    # The added sweater keeps the search's pairing rules: never over a polo (Codex review).
    polo = g(140, "base", "navy pique polo", "polo", 2)
    d = plan(pack_of(polo, KNIT, COAT, CHINOS, SNEAK), [need(2, "", ("travel",), True)],
             closet=[polo, TEE, KNIT, COAT, CHINOS, SNEAK], days=[day("2027-01-11", 6, 12)])[0]["picks"]
    assert not (d["base"] == polo["id"] and d["mid"] == KNIT["id"]), d
    # Four thin cardigans fill the search's shortlist; the packed sweater still wins
    # for the cabin (Codex review).
    thin = [g(150 + k, "mid", f"light cotton cardigan {k}", "cardigan", 2, roles=["mid"], level=2) for k in range(4)]
    closet = [TEE, *thin, KNIT, CHINOS, SNEAK]
    d = plan(pack_of(*closet), [need(2, "", ("travel",), True)], closet=closet,
             days=[day("2027-05-01", 18, 24)])[0]["picks"]
    assert d["mid"] == KNIT["id"], d
    # Each variant is judged afresh (funnel._evaluate): no light jacket over the sweater
    # where the sweater alone does, and the dress-level band holds — a level-4 knit
    # listed first does not beat the in-band one (Codex review, 2026-12-27).
    jacket = g(130, "outer", "navy light jacket", "jacket", 3)
    smart = g(160, "mid", "black cashmere turtleneck", "turtleneck", 3, roles=["mid"], level=4)
    closet = [TEE, *thin, smart, jacket, KNIT, CHINOS, SNEAK]
    d = plan(pack_of(*closet), [need(2, "", ("travel",), True)], closet=closet,
             days=[day("2027-05-01", 18, 24)])[0]["picks"]
    assert d["mid"] == KNIT["id"] and d["outer"] is None, d


def test_a_cardigan_worn_as_the_outer_layer_rotates_too():
    """A cardigan worn as the outer layer three mornings running is a repeat; the
    spare sweater at home comes along (Codex review, 2026-12-27)."""
    cardi = g(123, "outer", "grey wool cardigan", "cardigan", 3, group="tops", roles=["mid", "outer"])
    knit2 = g(120, "mid", "grey lambswool sweater", "sweater", 3)
    closet = [OXFORD, BLUE, TEE, cardi, knit2, CHINOS, SNEAK]
    pack = pack_of(OXFORD, BLUE, TEE, cardi, CHINOS, SNEAK)
    days = [day(f"2027-04-1{k}", 10, 16) for k in range(3)]
    p = plan(pack, [need(2, "")] * 3, closet=closet, days=days)
    worn = [[d["picks"]["mid"], d["picks"]["outer"]] for d in p]
    assert not all(cardi["id"] in w for w in worn), worn


def test_four_polos_do_not_crowd_the_cabin_sweater_out():
    """A meetings day after a 6-12C flight: four polos fill the destination's shortlist
    and no sweater goes over a polo; the cabin's own search finds shirt and sweater
    (Codex review, 2026-12-27)."""
    polos = [g(180 + k, "base", f"navy pique polo {k}", "polo", 2) for k in range(4)]
    closet = [*polos, OXFORD, KNIT, COAT, CHINOS, DERBY]
    d = plan(pack_of(*closet), [need(3, "office", ("meetings",), True)], closet=closet,
             days=[day("2027-01-11", 6, 12)])[0]["picks"]
    assert d["mid"] == KNIT["id"] and d["base"] == OXFORD["id"] and d["outer"] == COAT["id"], d
    # Polos preferred, so the destination's four are polos and coat: the cabin's own
    # search still offers the shirt and sweater under that coat.
    w = tripplan._weather(day("2027-01-11", 6, 12), True)
    polo_first = frozenset(p["id"] for p in polos)
    ctx = ([], "man", {}, float("inf"))
    shortlist = tripplan._best(w, closet, need(3, "office", ("meetings",), True), ctx, polo_first)
    assert all(o.picks["base"] in polo_first for o in shortlist), "the fixture fills the shortlist with polos"
    offered = tripplan._best(w, closet, need(3, "office", ("meetings",), True), ctx, polo_first, cabin=True)
    assert any(o.picks.get("base") == OXFORD["id"] and o.picks.get("mid") == KNIT["id"]
               and o.picks.get("outer") == COAT["id"] for o in offered), [o.picks for o in offered]


def test_a_rainy_flight_still_gets_the_dry_boots():
    """Rain at 0-4C on a travel day: waterproof boots too warm for the cabin are no
    reason to keep the mesh trainers (Codex review, 2026-12-27)."""
    mesh = g(30, "footwear", "grey mesh running trainers", "sneakers", 2, material="mesh")
    boots = g(31, "footwear", "brown leather boots", "boots", 5, waterproof=True)
    closet = [TEE, KNIT, COAT, CHINOS, mesh, boots]
    wet = [day("2027-01-11", 0, 4, rain=90, code=63)]
    d = plan(pack_of(TEE, KNIT, COAT, CHINOS, mesh), [need(2, "", ("travel",), True)], closet=closet,
             days=wet)[0]["picks"]
    assert d["footwear"] == boots["id"], d


def test_a_sweater_filed_as_outer_still_rotates_alone():
    """A spare cardigan filed under outer but worn as a mid: it is found in the
    tops-only search, so no trousers or shoes come with it (Codex review)."""
    cardi = g(123, "outer", "grey wool cardigan", "cardigan", 3, group="tops", roles=["mid", "outer"])
    chinos2 = g(121, "bottoms", "khaki chinos", "chinos", 3)
    sneak2 = g(122, "footwear", "navy leather sneakers", "sneakers", 2)
    closet = [OXFORD, BLUE, TEE, KNIT, cardi, COAT, CHINOS, SNEAK, chinos2, sneak2]
    pack = pack_of(OXFORD, BLUE, TEE, KNIT, COAT, CHINOS, SNEAK)
    before = {p["id"] for p in pack}
    plan(pack, [need(2, "")] * 3, closet=closet)
    added = [p["id"] for p in pack if p["id"] not in before]
    assert chinos2["id"] not in added and sneak2["id"] not in added, added


def test_an_interview_after_landing_is_dressed_for_before_the_cabin():
    """An interview on a travel day: the blazer and wool trousers, not a sweater and
    chinos for the flight (Codex review, 2026-12-27)."""
    light = g(132, "mid", "charcoal wool blazer", "blazer", 2, group="outerwear")
    closet = [OXFORD, BLUE, TEE, KNIT, light, COAT, CHINOS, WOOL, SNEAK, DERBY]
    d = plan(pack_of(*closet), [need(4, "office", ("an interview",), True)], closet=closet,
             days=[day("2027-03-01", 18, 24)])[0]["picks"]
    assert d["mid"] == light["id"] and d["bottoms"] == WOOL["id"], {s: i for s, i in d.items() if i}


def test_socks_are_never_the_shoes():
    socks = g(20, "footwear", "black socks", "socks", 1, count=6)
    pack = pack_of(OXFORD, KNIT, COAT, CHINOS, socks)
    p = plan(pack, [need()], closet=[*CLOSET, socks])
    assert p[0]["picks"]["footwear"] != socks["id"]


def test_a_cold_trip_does_not_wear_summer_legs():
    shorts = g(21, "bottoms", "khaki shorts", "shorts", 1)
    cold = [day("2027-01-11", lo=-4, hi=2)]
    pack = pack_of(OXFORD, KNIT, COAT, shorts, SNEAK)
    p = plan(pack, [need()], closet=[*CLOSET, shorts], days=cold)
    assert p[0]["picks"]["bottoms"] != shorts["id"]


def test_nothing_to_wear_leaves_the_morning_out_rather_than_inventing_one():
    assert plan([], [need()], closet=[]) == []


# ── the wiring ────────────────────────────────────────────────────────────────

@pytest.fixture
def api(monkeypatch):
    seen: dict = {}

    async def fake_range(lat, lon, start, end, tz=None):
        d0 = dt.date.fromisoformat(start)
        ds = [day((d0 + dt.timedelta(days=k)).isoformat()) for k in range(3)]
        return {"days": ds, "summary": {"nDays": 3, "loMin": 4, "hiMax": 10, "swing": 6, "windMax": 3,
                                        "isSnow": False, "isRain": False, "rainDays": 0, "mode": "forecast"}}

    async def fake_chat(messages, max_tokens, timeout=45, **kw):
        seen.setdefault("prompts", []).append(messages[0]["content"])
        return ('{"pack": [{"id": "p1", "qty": 1, "why": "a"}, {"id": "p2", "qty": 1, "why": "a"},'
                ' {"id": "p4", "qty": 1, "why": "b"}, {"id": "p6", "qty": 1, "why": "c"},'
                ' {"id": "p8", "qty": 1, "why": "d"}, {"id": "p11", "qty": 1, "why": "e"}],'
                ' "gaps": [], "bullets": ["Tops: shirts"], "tip": "Pack light."}')

    monkeypatch.setattr(srv.weather, "forecast_range", fake_range)
    monkeypatch.setattr(llm, "_chat", fake_chat)
    c = TestClient(srv.app)
    c.seen = seen
    return c


def _body(**over):
    start = dt.date.today() + dt.timedelta(days=2)
    body = {"lat": 35.68, "lon": 139.77, "start": start.isoformat(), "end": (start + dt.timedelta(days=2)).isoformat(),
            "type": "business", "gender": "man", "styles": ["smart", "casual"], "closet": CLOSET, "travelKm": 10800,
            "occasions": [{"date": (start + dt.timedelta(days=1)).isoformat(), "kind": "interview"}]}
    body.update(over)
    return body


def test_the_interview_reaches_the_plan_and_the_prompt(api):
    d = api.post("/packing", json=_body()).json()
    assert [x["for"] for x in d["plan"]] == [["travel"], ["an interview"], ["travel"]]
    assert d["plan"][1]["picks"]["mid"] == BLAZER["id"]
    assert "ON THE TRIP" in api.seen["prompts"][0] and "an interview — dress level 4" in api.seen["prompts"][0]


def test_an_occasion_of_another_kind_is_refused():
    body = _body(occasions=[{"date": dt.date.today().isoformat(), "kind": "BLUEPRINT final interview"}])
    assert TestClient(srv.app).post("/packing", json=body).status_code == 422


def test_an_older_app_without_occasions_still_plans(api):
    body = _body()
    del body["occasions"]
    d = api.post("/packing", json=body).json()
    assert len(d["plan"]) == 3 and d["plan"][1]["for"] == []
