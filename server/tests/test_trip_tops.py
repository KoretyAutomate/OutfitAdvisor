"""A trip morning always has a real top: a shirt, polo or tee, never the undershirt
under a knit (user, 2026-12-27: an undershirt under a cardigan on both travel days,
"What even happened to the standard rule?"). Fictional closet only."""
from test_trip_plan import CHINOS, CLOSET, COAT, DAYS, KNIT, OXFORD, BLUE, SNEAK, TEE, g, need, pack_of, plan

UNDER = g(40, "inner", "white long-sleeve crewneck undershirt", "undershirt", 2)
POLO = g(41, "base", "navy long-sleeve polo", "polo", 2)
CARDI = g(42, "mid", "grey waffle-knit cardigan", "cardigan", 3)
COLD = [{**d, "lo": 1, "hi": 4} for d in DAYS]


def test_a_travel_day_wears_a_shirt_rather_than_the_undershirt_under_a_cardigan():
    """The screenshot: the relaxed travel day set the shirt aside for the polo, the polo
    cannot go under the knit, and the undershirt became the top."""
    closet = [UNDER, POLO, OXFORD, CARDI, COAT, CHINOS, SNEAK]
    pack = pack_of(*closet)
    p = plan(pack, [need(2, "", ("travel",), True)], closet=closet, days=COLD)
    picks = p[0]["picks"]
    assert picks.get("base"), {s: i for s, i in picks.items() if i}


def test_a_relaxed_travel_day_fetches_no_tee_while_shirts_are_packed():
    """Relaxed is worth no suitcase room: the packed shirts dress the travel day before
    a tee is brought from home for it."""
    pack = pack_of(OXFORD, BLUE, KNIT, COAT, CHINOS, SNEAK)
    p = plan(pack, [need(2, "", ("travel",), True)], closet=CLOSET)
    assert TEE["id"] not in {x["id"] for x in pack}
    assert p[0]["picks"]["base"] in (OXFORD["id"], BLUE["id"])


def test_the_last_travel_day_does_not_repeat_the_first():
    """User, 2026-12-27: the first travel day's tee, sweater and trousers again on the
    last, the interview between ("Make sure the same outfit is not recommended twice")."""
    from test_trip_plan import WOOL
    tee2 = g(43, "base", "white t-shirt", "t_shirt", 1)
    knit2 = g(44, "mid", "black v-neck sweater", "sweater", 3)
    knit3 = g(45, "mid", "grey crew-neck sweater", "sweater", 3)
    chinos2 = g(46, "bottoms", "black chinos", "trousers", 3)
    closet = [TEE, tee2, OXFORD, KNIT, knit2, knit3, COAT, CHINOS, chinos2, WOOL, SNEAK]
    travel = need(2, "", ("travel",), True)
    # One relaxed outfit packed, the office day's own, and the others at home.
    pack = pack_of(TEE, KNIT, CHINOS, OXFORD, knit2, WOOL, COAT, SNEAK)
    p = plan(pack, [travel, need(3, "office", ("meetings",)), travel], closet=closet, days=COLD)
    first, last = ({s: d["picks"].get(s) for s in ("base", "mid", "bottoms")} for d in (p[0], p[2]))
    # Each has a second: none is worn again, not just the outfit as a whole.
    assert all(first[s] != last[s] for s in first), (first, last)
