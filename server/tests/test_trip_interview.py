"""An interview is the office day made as smart as it can be, no layer added (user,
2026-12-27: "just simply take office outfit but make it as smart as possible as a
rule"). Fictional closet only."""
from test_trip_plan import BLAZER, CHINOS, COAT, DAYS, DERBY, KNIT, OXFORD, SNEAK, WOOL, day, g, need, pack_of, plan

import check
import funnel
import picks as pk
import rules
import smarten
import tripplan

POLO = g(50, "base", "navy long-sleeve polo", "polo", 2)
COLD = [day(d["date"], 2, 6) for d in DAYS]
INTERVIEW = need(4, "office", ("an interview",))


def test_each_garment_of_the_office_day_is_at_its_smartest():
    closet = [POLO, OXFORD, KNIT, COAT, CHINOS, WOOL, SNEAK, DERBY]
    d = plan(pack_of(POLO, KNIT, COAT, CHINOS, SNEAK), [INTERVIEW], closet=closet, days=COLD)[0]["picks"]
    assert (d["base"], d["bottoms"], d["footwear"]) == (OXFORD["id"], WOOL["id"], DERBY["id"]), d


def test_the_interview_wears_the_office_days_layers_and_no_more():
    """The office day wears a sweater under the coat: the interview wears one layer
    there too, the smartest owned (the blazer), never the sweater AND a blazer."""
    closet = [OXFORD, KNIT, BLAZER, COAT, WOOL, DERBY]
    d = plan(pack_of(*closet), [INTERVIEW], closet=closet, days=COLD)[0]["picks"]
    worn = [s for s in ("inner", "base", "mid", "outer") if d.get(s)]
    office = plan(pack_of(*closet), [need(3, "office", ("meetings",))], closet=closet, days=COLD)[0]["picks"]
    assert worn == [s for s in ("inner", "base", "mid", "outer") if office.get(s)], (d, office)


def test_a_smarter_garment_their_rules_ban_is_not_worn():
    ban = rules.clean_rules([{"kind": "avoid_pair", "a": {"type": "shirt"}, "b": {"type": "dress_shoes"}}])
    closet = [OXFORD, KNIT, COAT, WOOL, SNEAK, DERBY]
    d = plan(pack_of(*closet), [INTERVIEW], closet=closet, days=COLD, rules=ban)[0]["picks"]
    assert not (d["base"] == OXFORD["id"] and d["footwear"] == DERBY["id"]), d


def test_new_shoes_take_a_belt_that_goes_with_them():
    """Codex review, 2026-12-27: black derbies kept the brown belt of the brown sneakers."""
    brown_sneak = g(51, "footwear", "brown leather sneakers", "sneakers", 2, colors=["brown"])
    brown_belt = g(52, "belt", "brown leather belt", "belt", 1, colors=["brown"])
    black_belt = g(53, "belt", "black leather belt", "belt", 1, colors=["black"])
    black_derby = g(54, "footwear", "black leather derby shoes", "dress_shoes", 2, colors=["black"])
    closet = [OXFORD, KNIT, COAT, WOOL, brown_sneak, brown_belt, black_belt, black_derby]
    d = plan(pack_of(OXFORD, KNIT, COAT, WOOL, brown_sneak, brown_belt), [INTERVIEW], closet=closet,
             days=COLD)[0]["picks"]
    assert d["footwear"] == black_derby["id"] and d.get("belt") != brown_belt["id"], d


def test_a_top_their_rule_banned_with_the_old_shoes_is_worn_once_they_change():
    """Codex review, 2026-12-27: no shirts with sneakers kept the polo after the derbies
    came — the top is looked at again once the shoes have changed."""
    d = _office(("shirt", "sneakers"))
    assert (d["base"], d["footwear"]) == (OXFORD["id"], DERBY["id"]), d


def test_a_cardigan_worn_as_the_outer_layer_gives_way_to_the_blazer():
    """Codex review, 2026-12-27: only a coat is the trip's; an outer cardigan is smartened."""
    cardi = g(55, "outer", "grey wool cardigan", "cardigan", 3, group="tops", roles=["outer"])
    blazer = g(56, "outer", "navy wool blazer", "blazer", 3, group="outerwear", roles=["outer"])
    closet = [OXFORD, cardi, blazer, WOOL, DERBY]
    mild = [day(DAYS[0]["date"], 11, 15)]
    d = plan(pack_of(OXFORD, cardi, WOOL, DERBY), [INTERVIEW], closet=closet, days=mild)[0]["picks"]
    assert d["outer"] == blazer["id"], d


def _office(*ban):
    closet = [POLO, OXFORD, KNIT, COAT, WOOL, SNEAK, DERBY]
    rs = tuple(rules.clean_rules([{"kind": "avoid_pair", "a": {"type": a}, "b": {"type": b}} for a, b in ban]))
    w = tripplan._weather(day(DAYS[0]["date"], 16, 21))
    full = check.Day.of(w, pk._index(closet), pk.Prefs(rules=rs, look=tripplan._look(INTERVIEW, "man", 0.0)))
    office = funnel.Outfit({"base": POLO["id"], "bottoms": WOOL["id"], "footwear": SNEAK["id"]}, 0.0, [], ("base",))
    return smarten.smartest(office, closet, set(), full, False).picks


def test_a_top_and_shoes_their_rules_pair_change_together():
    """Codex review, 2026-12-27: no shirt with sneakers and no polo with derbies — no one
    swap pairs, the shirt and the derbies do."""
    d = _office(("shirt", "sneakers"), ("polo", "dress_shoes"))
    assert (d["base"], d["footwear"]) == (OXFORD["id"], DERBY["id"]), d


def test_equally_smart_trousers_still_rotate_across_interview_mornings():
    """Codex review, 2026-12-27: the same wool trousers three mornings running."""
    wool2 = g(57, "bottoms", "charcoal wool trousers", "trousers", 4)
    closet = [OXFORD, KNIT, COAT, CHINOS, WOOL, wool2, DERBY]
    p = plan(pack_of(OXFORD, KNIT, COAT, CHINOS, DERBY), [INTERVIEW] * 3, closet=closet, days=COLD)
    legs = [d["picks"]["bottoms"] for d in p]
    assert all(a != b for a, b in zip(legs, legs[1:], strict=False)), legs
