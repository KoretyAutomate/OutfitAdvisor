"""An interview is the office day made as smart as it can be, no layer added (user,
2026-12-27: "just simply take office outfit but make it as smart as possible as a
rule"). Fictional closet only."""
from test_trip_plan import BLAZER, CHINOS, COAT, DAYS, DERBY, KNIT, OXFORD, SNEAK, WOOL, g, need, pack_of, plan

import rules

POLO = g(50, "base", "navy long-sleeve polo", "polo", 2)
COLD = [{**d, "lo": 2, "hi": 6} for d in DAYS]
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
