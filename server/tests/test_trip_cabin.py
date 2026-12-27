"""Travel mornings in the cabin: hours sitting still in a cold plane, the coat in the
overhead bin (user, 2026-12-27: "Airplanes are usually cold and need a solution for
that"). Fixtures from test_trip_plan; fictional data only."""
from test_trip_plan import (BLUE, CHINOS, COAT, DERBY, KNIT, OXFORD, SNEAK, TEE, WOOL, day, g, need, pack_of,
                            plan)

import tripplan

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
    # Nothing packed to wear under it: the T-shirt comes from home, or the sweater
    # would be the only top after landing (Codex review).
    pack = pack_of(heavy, CHINOS, SNEAK)
    d = plan(pack, [need(2, "", ("travel",), True)], closet=closet, days=[day("2027-07-01", 24, 30)])[0]["picks"]
    assert d["base"] == TEE["id"], d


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


def test_an_interview_after_landing_is_dressed_for_before_the_cabin():
    """An interview on a travel day: the blazer and wool trousers, not a sweater and
    chinos for the flight (Codex review, 2026-12-27)."""
    light = g(132, "mid", "charcoal wool blazer", "blazer", 2, group="outerwear")
    closet = [OXFORD, BLUE, TEE, KNIT, light, COAT, CHINOS, WOOL, SNEAK, DERBY]
    d = plan(pack_of(*closet), [need(4, "office", ("an interview",), True)], closet=closet,
             days=[day("2027-03-01", 18, 24)])[0]["picks"]
    assert d["mid"] == light["id"] and d["bottoms"] == WOOL["id"], {s: i for s, i in d.items() if i}


def test_a_cardigan_the_cabin_chose_is_not_swapped_for_a_jacket():
    """The cabin search wears an outer-only wool cardigan; four light jackets fill the
    destination's shortlist. The cardigan must not be replaced by a coat or nothing on
    the way out of the cabin search (Codex review, 2026-12-27)."""
    jackets = [g(190 + k, "outer", f"light nylon jacket {k}", "jacket", 2) for k in range(4)]
    cardi = g(195, "outer", "grey wool cardigan", "cardigan", 3, group="tops", roles=["outer"])
    closet = [TEE, *jackets, cardi, CHINOS, SNEAK]
    w = tripplan._weather(day("2027-05-01", 18, 24), True)
    offered = tripplan._best(w, closet, need(2, "", ("travel",), True), ([], "man", {}, float("inf")), cabin=True)
    assert any(o.picks.get("outer") == cardi["id"] for o in offered), [o.picks.get("outer") for o in offered]
    d = plan(pack_of(*closet), [need(2, "", ("travel",), True)], closet=closet,
             days=[day("2027-05-01", 18, 24)])[0]["picks"]
    assert d["outer"] == cardi["id"] or d["mid"], d


def test_an_outer_only_cardigan_rotates_without_trousers_and_shoes():
    """Two cardigans that can only be worn as the outer layer: the second comes along
    for variety, the spare chinos and sneakers stay home (Codex review, 2026-12-27)."""
    c1 = g(196, "outer", "grey wool cardigan", "cardigan", 3, group="tops", roles=["outer"])
    c2 = g(197, "outer", "navy wool cardigan", "cardigan", 3, group="tops", roles=["outer"])
    chinos2 = g(121, "bottoms", "khaki chinos", "chinos", 3)
    sneak2 = g(122, "footwear", "navy leather sneakers", "sneakers", 2)
    closet = [OXFORD, BLUE, TEE, c1, c2, CHINOS, SNEAK, chinos2, sneak2]
    pack = pack_of(OXFORD, BLUE, TEE, c1, CHINOS, SNEAK)
    before = {p["id"] for p in pack}
    plan(pack, [need(2, "")] * 3, closet=closet, days=[day(f"2027-04-1{k}", 10, 16) for k in range(3)])
    added = [p["id"] for p in pack if p["id"] not in before]
    assert chinos2["id"] not in added and sneak2["id"] not in added, added


def test_a_hot_arrival_keeps_the_outer_cardigan_for_the_cabin():
    """24-30C on arrival, a warm cardigan that can only be the outer layer: worn on
    board over a T-shirt, not swapped for a sweater from home (Codex review)."""
    cardi = g(198, "outer", "charcoal wool cardigan", "cardigan", 4, group="tops", roles=["outer"])
    heavy = g(170, "mid", "chunky wool sweater", "sweater", 4)
    closet = [TEE, cardi, heavy, CHINOS, SNEAK]
    pack = pack_of(TEE, cardi, CHINOS, SNEAK)
    d = plan(pack, [need(2, "", ("travel",), True)], closet=closet, days=[day("2027-07-01", 24, 30)])[0]["picks"]
    assert d["outer"] == cardi["id"] and d["mid"] is None, d


def test_the_cabin_outfit_keeps_dry_shoes_on_a_wet_day():
    """Four polos preferred, rain at 6-7C: the shirt and sweater the cabin search finds
    go with the waterproof boots, not mesh trainers (Codex review)."""
    polos = [g(180 + k, "base", f"navy pique polo {k}", "polo", 2) for k in range(4)]
    mesh = g(30, "footwear", "grey mesh running trainers", "sneakers", 2, material="mesh")
    boots = g(31, "footwear", "brown leather boots", "boots", 5, waterproof=True)
    closet = [*polos, OXFORD, KNIT, COAT, CHINOS, mesh, boots]
    w = tripplan._weather(day("2027-01-11", 6, 7, rain=90, code=63), True)
    offered = tripplan._best(w, closet, need(2, "", ("travel",), True), ([], "man", {}, float("inf")),
                             frozenset(p["id"] for p in polos), cabin=True)
    warm = [o for o in offered if o.picks.get("base") == OXFORD["id"] and o.picks.get("mid") == KNIT["id"]]
    assert warm and all(o.picks.get("footwear") == boots["id"] for o in warm), [o.picks for o in warm]


def test_a_dress_and_trousers_never_meet_in_the_cabin_merge():
    """A dress is its own legs: one chosen for the cabin takes the trousers off, and
    separates over a destination dress bring theirs (Codex review, 2026-12-27)."""
    dress = g(200, "base", "navy knit dress", "dress", 3, group="onepiece")
    by_item = {i["id"]: i for i in (dress, TEE, CHINOS)}
    seps = {"base": TEE["id"], "bottoms": CHINOS["id"], "footwear": SNEAK["id"], "outer": COAT["id"]}
    one = {"base": dress["id"], "bottoms": None, "footwear": SNEAK["id"]}
    assert tripplan._merge(seps, one, by_item)["bottoms"] is None
    assert tripplan._merge(one, seps, by_item)["bottoms"] == CHINOS["id"]
    assert tripplan._merge(seps, {"base": OXFORD["id"], "mid": KNIT["id"]}, by_item)["bottoms"] == CHINOS["id"]


def test_the_cabin_step_stops_at_the_request_deadline():
    """Past the request's time nothing more is expanded (Codex review)."""
    import time
    w = tripplan._weather(day("2027-01-11", 6, 12), True)
    outs = tripplan._best(w, [TEE, KNIT, COAT, CHINOS, SNEAK], need(2, "", ("travel",), True),
                          ([], "man", {}, float("inf")))
    t = time.monotonic()
    assert tripplan._cabin_layers(outs, (None, None), 2, until=time.monotonic() - 1) == []
    assert time.monotonic() - t < 0.05


def test_a_flight_to_the_heat_wears_trousers_on_board():
    """Four pairs of shorts fill the destination's shortlist at 28-34C; the cabin's own
    search finds the chinos, and the morning keeps them (Codex review, 2026-12-27)."""
    shorts = [g(220 + k, "bottoms", f"khaki shorts {k}", "shorts", 1) for k in range(4)]
    light = g(230, "bottoms", "light cotton chinos", "chinos", 2)   # fine at 34C, warm enough at 16C
    closet = [TEE, KNIT, *shorts, light, SNEAK]
    d = plan(pack_of(*closet), [need(2, "", ("travel",), True)], closet=closet,
             days=[day("2027-07-01", 28, 34)])[0]["picks"]
    assert d["bottoms"] == light["id"], d
