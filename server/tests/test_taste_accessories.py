"""Accessories in What I wore (user, 2026-12-29: "Accessories are missing"). The log
keeps the five accessory slots, and the scarf worn on days like today is the one
accessories.dress reaches for; pairs stay clothes (taste._pairs)."""
import datetime as dt
from dataclasses import replace

import funnel
import picks as pk
import style
import taste
from wardrobe_fixtures import JEANS, SNEAK, TEE, day, g, weather

TODAY = "2026-10-11"
COAT = g("coat00001", "navy wool coat", "outerwear", "coat", ["outer"], 4)
KNIT = g("knit00001", "grey wool sweater", "knitwear", "sweater", ["mid"], 3)
SCARF_A = g("scrfa0001", "navy wool scarf", "accessories", "scarf", ["neck"], 2)
SCARF_B = g("scrfb0001", "grey wool scarf", "accessories", "scarf", ["neck"], 2, colors=["grey"])
BELT = g("belt00001", "brown leather belt", "accessories", "belt", ["belt"], 1)
CLOSET = [TEE, KNIT, COAT, JEANS, SNEAK, SCARF_A, SCARF_B]


def E(days_ago, **picks):
    d = (dt.date.fromisoformat(TODAY) - dt.timedelta(days=days_ago)).isoformat()
    return {"day": d, "occasion": "off", "temp": 2.0, "peak": 5.0, "rain": 0, "wind": 2,
            "picks": {s: i["id"] for s, i in picks.items()}, "chose": [], "at": 1}


def build(entries):
    return taste.build(taste.clean_worn(entries), CLOSET, {}, "off", 2.0, weather(2))


def test_the_log_keeps_every_accessory_slot_and_drops_the_folded_line():
    e = E(1, base=TEE, neck=SCARF_B, belt=BELT, head=COAT, hands=KNIT, umbrella=SNEAK)
    e["picks"]["accessories"] = SCARF_A["id"]
    got = taste.clean_worn([e])[0]["picks"]
    assert set(got) == {"base", "neck", "belt", "head", "hands", "umbrella"}


def test_a_scarf_worn_on_days_like_today_gets_the_bonus():
    t = build([E(n, base=TEE, mid=KNIT, outer=COAT, bottoms=JEANS, footwear=SNEAK, neck=SCARF_B) for n in (1, 2, 3)])
    assert t.bonus(SCARF_B["id"], "neck") > 0
    assert t.bonus(SCARF_A["id"], "neck") == 0


def test_pairs_stay_clothes():
    t = build([E(n, base=TEE, mid=KNIT, neck=SCARF_B, belt=BELT) for n in (1, 2, 3)])
    assert t.pairs_
    assert all(s in taste.VISIBLE for k in t.pairs_ for s, _ in k)


def _scarf(t):
    p = replace(pk.Prefs(), look=style.Look("casual", "man", "off"), taste=t)
    d = day(2, *CLOSET, prefs=p)
    r = funnel.search(funnel.Ctx(d, funnel.target_level(d.look)))
    return r.outfits[0].picks.get("neck")


def test_the_logged_scarf_is_the_one_worn():
    plain = _scarf(None)
    other = SCARF_A if plain == SCARF_B["id"] else SCARF_B
    t = build([E(n, base=TEE, mid=KNIT, outer=COAT, bottoms=JEANS, footwear=SNEAK, neck=other) for n in (1, 2, 3)])
    assert plain is not None
    assert _scarf(t) == other["id"]
