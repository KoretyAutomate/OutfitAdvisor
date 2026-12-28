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
