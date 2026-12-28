"""
smarten.py — an interview is the office day, made as smart as it can be.

User, 2026-12-27: "interview outfit should match Office day or most smart looking
view ... we should not build additional layers, just simply take office outfit but
make it as smart as possible as a rule." So the interview morning is first dressed as
an office day (tripplan), then each garment it wears is swapped, slot by slot, for the
smartest one owned that plays the same part. The shape never changes: no layer is
added for the occasion — no blazer over a shirt that the office day had no jacket for
— and none is taken away. The coat stays the trip's (one coat, tripplan._trip_coat).

A swap is kept only where the morning is no worse for it: no more hard issues (their
rules, warmth, the stacking rules), no more issues of any kind, and no shoes that soak
through on a wet one. Not the cabin: an interview after landing is dressed for first,
as tripplan._short has it.
"""
import dataclasses

import check
import garment

# What is swapped, most seen first: the top, the trousers, the shoes, then the layer
# over the top where the office day wore one. Not the coat, not the undershirt.
SLOTS = ("base", "bottoms", "footwear", "mid")
# Kinds a garment level ties with smarter ones (garment.TYPE_LEVEL): a polo is a 3 like
# a button-up, leather sneakers a 3 like chukkas. On a tie, the other one is smarter.
CASUAL = {"base": frozenset({"polo", "t_shirt", "tank"}), "footwear": frozenset({"sneakers"})}


def smartness(item: dict, slot: str) -> tuple[int, bool]:
    return garment.level(item), item.get("type") not in CASUAL.get(slot, ())


def _roles(item: dict) -> list[str]:
    return list(item.get("roles") or [item["category"]])


def smartest(o, wearable: list[dict], packed: set, full: "check.Day", wet: bool):
    """`o` (a funnel.Outfit) with each garment in SLOTS at its smartest. Among equally
    smart garments, a packed one first: no fetch for taste alone."""
    by_id = {i["id"]: i for i in wearable}

    def cost(p: dict) -> tuple[int, int]:
        found = check.issues(p, full)
        return len(check.hard(found)), len(found)

    picks = dict(o.picks)
    now = cost(picks)
    for slot in SLOTS:
        cur = by_id.get(picks.get(slot) or "")
        if cur is None:
            continue
        worn = {v for v in picks.values() if v}
        better = [i for i in wearable if slot in _roles(i) and i["id"] not in worn
                  and smartness(i, slot) > smartness(cur, slot)
                  and not (wet and slot == "footwear" and garment.wets_through(i) and not garment.wets_through(cur))]
        better.sort(key=lambda i: (smartness(i, slot), i["id"] in packed, i["id"]), reverse=True)
        for i in better:
            trial = {**picks, slot: i["id"]}
            c = cost(trial)
            if c <= now:
                picks, now = trial, c
                break
    return dataclasses.replace(o, picks=picks)
