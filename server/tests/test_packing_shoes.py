"""
Trip lists repaired for a cold trip: shoes and trousers that replace dropped summer
legs go with what is packed, and every planned morning can be dressed (pre-push gate
rounds, 2026-11-24). Split from test_packing_round.py at the 600-line ceiling.
"""
import packing
from test_packing_round import days, item


def test_replacement_shoes_are_ones_the_packed_trousers_may_be_worn_with():
    """Sneakers banned with jeans: the loafers replace the sandals, not the sneakers that
    would leave every planned morning without shoes (pre-push gate, 2026-11-24)."""
    sandals = dict(item(60, "footwear", "sandals", typ="sandals"), warmth=1)
    sneakers = dict(item(61, "footwear", "sneakers", typ="sneakers"), warmth=2)
    loafers = dict(item(62, "footwear", "loafers", typ="loafers"), warmth=2)
    jeans = dict(item(5, "bottoms", "blue jeans", typ="jeans"), warmth=3)
    pack = [{"id": "itm-00000060", "category": "footwear", "label": "sandals", "qty": 1, "why": "x"},
            {"id": jeans["id"], "category": "bottoms", "label": "blue jeans", "qty": 1, "why": "x"}]
    ban = [{"kind": "avoid_pair", "a": {"type": "sneakers"}, "b": {"type": "jeans"}}]
    out = packing.top_up([dict(p) for p in pack], [sandals, sneakers, loafers, jeans], 1, ["casual"],
                         band=(-2, 6), user_rules=ban)
    assert [p["id"] for p in out if p["category"] == "footwear"] == [loafers["id"]]
    out = packing.top_up([dict(p) for p in pack], [sandals, sneakers, loafers, jeans], 1, ["casual"], band=(-2, 6))
    assert [p["id"] for p in out if p["category"] == "footwear"] == [sneakers["id"]], "no rule: the first pair"


def test_shoes_are_chosen_for_trousers_they_own():
    """Two pairs of shoes, one banned with every pair of trousers they own: the other."""
    sandals = dict(item(110, "footwear", "sandals", typ="sandals"), warmth=1)
    sneakers = dict(item(111, "footwear", "sneakers", typ="sneakers"), warmth=2)
    boots = dict(item(112, "footwear", "boots", typ="boots"), warmth=3)
    jeans = dict(item(113, "bottoms", "jeans", typ="jeans"), warmth=3)
    ban = [{"kind": "avoid_pair", "a": {"type": "jeans"}, "b": {"type": "sneakers"}}]
    pack = [{"id": sandals["id"], "category": "footwear", "label": "sandals", "qty": 1, "why": "x"}]
    out = packing.top_up(pack, [sandals, sneakers, boots, jeans], 1, ["casual"], band=(3, 8), user_rules=ban)
    assert [p["id"] for p in out if p["category"] == "footwear"] == [boots["id"]], out


def test_shoes_follow_the_trousers_added_after_them():
    """The jeans join the list after the shoes are chosen; the coverage check runs again
    for the mornings they make (pre-push gate, 2026-11-24)."""
    sandals = dict(item(150, "footwear", "sandals", typ="sandals"), warmth=1)
    sneakers = dict(item(151, "footwear", "sneakers", typ="sneakers"), warmth=2)
    loafers = dict(item(152, "footwear", "loafers", typ="loafers"), warmth=2)
    jeans = dict(item(153, "bottoms", "jeans", typ="jeans"), warmth=3)
    tee = dict(item(154, "base", "tee", typ="t_shirt"), warmth=2)
    ban = [{"kind": "avoid_pair", "a": {"type": "sneakers"}, "b": {"type": "jeans"}}]
    pack = [{"id": sandals["id"], "category": "footwear", "label": "sandals", "qty": 1, "why": "x"},
            {"id": sneakers["id"], "category": "footwear", "label": "sneakers", "qty": 1, "why": "x"},
            {"id": tee["id"], "category": "base", "label": "tee", "qty": 1, "why": "x"}]
    pack = packing.top_up(pack, [sandals, sneakers, loafers, jeans, tee], 1, ["casual"], band=(3, 8), user_rules=ban)
    ids = {p["id"] for p in pack}
    assert jeans["id"] in ids and loafers["id"] in ids, pack


def test_a_banned_morning_gets_no_shoes_of_its_own():
    """The tee and the jeans are banned together: no morning wears both, so the boots
    banned with the tee need no second pair beside them."""
    sandals = dict(item(160, "footwear", "sandals", typ="sandals"), warmth=1)
    boots = dict(item(161, "footwear", "boots", typ="boots"), warmth=3)
    loafers = dict(item(162, "footwear", "loafers", typ="loafers"), warmth=2)
    tee = dict(item(163, "base", "tee", typ="t_shirt"), warmth=2)
    jeans = dict(item(164, "bottoms", "jeans", typ="jeans"), warmth=3)
    ban = [{"kind": "avoid_pair", "a": {"type": "boots"}, "b": {"type": "t_shirt"}},
           {"kind": "avoid_pair", "a": {"type": "t_shirt"}, "b": {"type": "jeans"}}]
    pack = [{"id": sandals["id"], "category": "footwear", "label": "sandals", "qty": 1, "why": "x"},
            {"id": boots["id"], "category": "footwear", "label": "boots", "qty": 1, "why": "x"},
            {"id": tee["id"], "category": "base", "label": "tee", "qty": 1, "why": "x"},
            {"id": jeans["id"], "category": "bottoms", "label": "jeans", "qty": 1, "why": "x"}]
    out = packing.top_up(pack, [sandals, boots, loafers, tee, jeans], 1, ["casual"], band=(3, 8), user_rules=ban)
    assert [p["id"] for p in out if p["category"] == "footwear"] == [boots["id"]], out


def test_thin_socks_stay_on_a_cold_trip_list():
    """Cotton socks are worn inside the boots: the leg floor never takes them off the
    list (pre-push gate, 2026-11-24)."""
    socks = dict(item(230, "footwear", "cotton socks", typ="socks"), warmth=1)
    boots = dict(item(231, "footwear", "boots", typ="boots"), warmth=3)
    pack = [{"id": i["id"], "category": i["category"], "label": i["label"], "qty": 1, "why": "x"}
            for i in (socks, boots)]
    assert packing.too_thin(pack, [socks, boots], 3, 8) == []
    out = packing.top_up([dict(p) for p in pack], [socks, boots], 1, ["casual"], band=(3, 8))
    assert socks["id"] in {p["id"] for p in out}


def test_underwear_still_counts_for_the_trip():
    """Briefs never fill an outfit slot, but they pack, and count, as underwear."""
    briefs = dict(item(240, "inner", "briefs", count=8, typ="briefs"), group="underwear")
    assert [i["id"] for i in packing.wearable_for([briefs], "inner", 3, 8)] == [briefs["id"]]
