"""An interview is the office day made as smart as it can be, no layer added (user,
2026-12-27: "just simply take office outfit but make it as smart as possible as a
rule"). Fictional closet only."""
from test_trip_plan import (BLAZER, CHINOS, COAT, DAYS, DERBY, KNIT, OXFORD, SNEAK, TEE, WOOL, day, g, need,
                             pack_of, plan)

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
    return smarten.smartest(office, closet, set(), full).picks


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


def test_a_sweater_worn_as_the_top_is_not_swapped_for_a_blazer_over_nothing():
    """Codex review, 2026-12-27: no shirt packed or owned, the sweater is the top."""
    from test_trip_plan import BLAZER
    closet = [KNIT, BLAZER, COAT, WOOL, DERBY]
    d = plan(pack_of(*closet), [INTERVIEW], closet=closet, days=COLD)[0]["picks"]
    assert d.get("base") or d.get("mid") == KNIT["id"], d


def test_a_smarter_shirt_brings_a_sweater_as_smart_as_the_old_one():
    """Codex review, 2026-12-27: the smarter shirt clashes with the green sweater, and
    the navy one, no smarter, is what makes it wearable."""
    red = g(58, "base", "red poplin shirt", "shirt", 2, level=4, colors=["red"])
    green = g(59, "mid", "green crew-neck sweater", "sweater", 3, colors=["green"])
    navy = g(60, "mid", "navy crew-neck sweater", "sweater", 3, colors=["navy"])
    rs = tuple(rules.clean_rules([{"kind": "avoid_pair", "a": {"type": "shirt", "color": "red"},
                                   "b": {"type": "sweater", "color": "green"}}]))
    assert rs
    closet = [OXFORD, red, green, navy, COAT, WOOL, DERBY]
    w = tripplan._weather(COLD[0])
    full = check.Day.of(w, pk._index(closet), pk.Prefs(rules=rs, look=tripplan._look(INTERVIEW, "man", 0.0)))
    office = funnel.Outfit({"base": OXFORD["id"], "mid": green["id"], "outer": COAT["id"], "bottoms": WOOL["id"],
                            "footwear": DERBY["id"]}, 0.0, [], ("base", "mid", "outer"))
    d = smarten.smartest(office, closet, set(), full).picks
    assert (d["base"], d["mid"]) == (red["id"], navy["id"]), d


def test_the_one_shirt_that_pairs_is_found_however_many_come_first():
    """Codex review, 2026-12-27: three shirts banned with the derbies, tried ahead of the fourth."""
    shirts = [g(61 + k, "base", f"shirt {k}", "shirt", 2, colors=[c])
              for k, c in enumerate(("blue", "pink", "grey", "white"))]
    ban = [("shirt", "sneakers"), ("polo", "dress_shoes")]
    rs = tuple(rules.clean_rules([{"kind": "avoid_pair", "a": {"type": a}, "b": {"type": b}} for a, b in ban]
                                 + [{"kind": "avoid_pair", "a": {"type": "shirt", "color": s["colors"][0]},
                                     "b": {"type": "dress_shoes"}} for s in shirts[1:]]))
    assert len(rs) == 5
    closet = [POLO, *shirts, WOOL, SNEAK, DERBY]
    w = tripplan._weather(day(DAYS[0]["date"], 16, 21))
    full = check.Day.of(w, pk._index(closet), pk.Prefs(rules=rs, look=tripplan._look(INTERVIEW, "man", 0.0)))
    office = funnel.Outfit({"base": POLO["id"], "bottoms": WOOL["id"], "footwear": SNEAK["id"]}, 0.0, [], ("base",))
    d = smarten.smartest(office, closet, set(), full).picks
    assert (d["base"], d["footwear"]) == (shirts[0]["id"], DERBY["id"]), d


def test_a_smarter_sweater_brings_a_shirt_as_smart_as_the_old_one():
    """The other way round: the companion is the earlier slot (the top)."""
    fine = g(65, "mid", "black cashmere sweater", "sweater", 3, level=4, colors=["black"])
    plain = g(66, "mid", "grey crew-neck sweater", "sweater", 3, colors=["grey"])
    rs = tuple(rules.clean_rules([{"kind": "avoid_pair", "a": {"type": "shirt", "color": "white"},
                                   "b": {"type": "sweater", "color": "black"}}]))
    assert rs
    white = g(67, "base", "white shirt", "shirt", 2, colors=["white"])
    blue = g(68, "base", "blue shirt", "shirt", 2, colors=["blue"])
    assert smarten.smartness(white, "base") == smarten.smartness(blue, "base")
    closet = [white, blue, plain, fine, COAT, WOOL, DERBY]
    w = tripplan._weather(COLD[0])
    full = check.Day.of(w, pk._index(closet), pk.Prefs(rules=rs, look=tripplan._look(INTERVIEW, "man", 0.0)))
    office = funnel.Outfit({"base": white["id"], "mid": plain["id"], "outer": COAT["id"], "bottoms": WOOL["id"],
                            "footwear": DERBY["id"]}, 0.0, [], ("base", "mid", "outer"))
    d = smarten.smartest(office, closet, set(), full).picks
    assert (d["base"], d["mid"]) == (blue["id"], fine["id"]), d


def test_a_dress_is_not_swapped_for_a_blouse_that_leaves_the_legs_bare():
    """Codex review, 2026-12-27: no skirt or trousers owned, the dress is the legs."""
    dress = g(69, "base", "navy knit dress", "dress", 3, group="onepiece")
    blouse = g(70, "base", "white silk blouse", "blouse", 2, level=4)
    closet = [dress, blouse, DERBY]
    w = tripplan._weather(day(DAYS[0]["date"], 23, 27))
    full = check.Day.of(w, pk._index(closet), pk.Prefs(look=tripplan._look(INTERVIEW, "woman", 0.0)))
    office = funnel.Outfit({"base": dress["id"], "footwear": DERBY["id"]}, 0.0, [], ("base",))
    assert smarten.smartness(blouse, "base") > smarten.smartness(dress, "base")
    assert smarten.smartest(office, closet, set(), full).picks["base"] == dress["id"]


def test_past_the_deadline_nothing_is_swapped():
    """Codex review, 2026-12-27: the plan's time is shared; past it the office day stands."""
    closet = [POLO, OXFORD, WOOL, SNEAK, DERBY]
    w = tripplan._weather(day(DAYS[0]["date"], 16, 21))
    full = check.Day.of(w, pk._index(closet), pk.Prefs(look=tripplan._look(INTERVIEW, "man", 0.0)))
    office = funnel.Outfit({"base": POLO["id"], "bottoms": WOOL["id"], "footwear": SNEAK["id"]}, 0.0, [], ("base",))
    assert smarten.smartest(office, closet, set(), full, smarten.Morning(until=0.0)).picks == office.picks
    assert smarten.smartest(office, closet, set(), full).picks != office.picks


def test_the_trip_coat_is_one_the_interview_can_be_smart_in():
    """Codex review, 2026-12-27: only the puffer packed; it became the trip's coat and
    its register kept the interview from the shirt and blazer, the overcoat at home."""
    from test_trip_coat import CLOSET as WITH_PUFFER
    from test_trip_coat import NEEDS, PUFFER
    pack = pack_of(TEE, KNIT, PUFFER, CHINOS, SNEAK)
    out = tripplan.dress_mornings(DAYS, NEEDS, WITH_PUFFER, pack, ([], "man", 3))
    assert out[1]["picks"]["outer"] == COAT["id"], out[1]["picks"]


def test_a_long_trip_lets_the_interview_wear_a_smarter_coat():
    """Codex review, 2026-12-27: past the planned mornings no coat is the trip's, and the
    packed puffer must not be frozen in place — the overcoat at home is smarter."""
    from test_trip_coat import CLOSET as WITH_PUFFER
    from test_trip_coat import NEEDS, PUFFER
    pack = pack_of(TEE, KNIT, PUFFER, CHINOS, SNEAK)
    out = tripplan.dress_mornings(DAYS, NEEDS, WITH_PUFFER, pack, ([], "man", 4))
    assert out[1]["picks"]["outer"] == COAT["id"], out[1]["picks"]


def test_a_smarter_shirt_that_is_too_warm_is_not_worn():
    """Codex review, 2026-12-27: a warmer formal shirt traded the light one's cold for
    too hot — the search serves cold as a last resort, never overheating."""
    light = g(71, "base", "light linen shirt", "shirt", 1, colors=["white"])
    heavy = g(72, "base", "heavy flannel dress shirt", "shirt", 5, level=4, colors=["blue"])
    closet = [light, heavy, WOOL, DERBY, KNIT]     # the sweater makes the light shirt's cold a fault
    w = tripplan._weather(day(DAYS[0]["date"], 10, 22))
    full = check.Day.of(w, pk._index(closet), pk.Prefs(look=tripplan._look(INTERVIEW, "man", 0.0)))
    office = funnel.Outfit({"base": light["id"], "bottoms": WOOL["id"], "footwear": DERBY["id"]}, 0.0, [], ("base",))
    hard = check.hard(check.issues({**office.picks, "base": heavy["id"]}, full))
    # The setup: one hard issue each way — cold in the light shirt, too warm in the heavy.
    assert hard - funnel.COLD and check.hard(check.issues(office.picks, full)) <= funnel.COLD, hard
    assert smarten.smartest(office, closet, set(), full).picks["base"] == light["id"]
