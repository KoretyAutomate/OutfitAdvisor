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
import funnel
import garment

# What is swapped, most seen first: the top, the trousers, the shoes, then the layers
# over the top the office day wore. Not the undershirt, and not a coat: one coat for the
# trip (tripplan._trip_coat) — a cardigan or blazer worn as the outer layer is smartened.
SLOTS = ("base", "bottoms", "footwear", "mid", "outer")
PASSES = 3      # a swap can free an earlier slot (no shirts with sneakers); then it is settled
# Kinds a garment level ties with smarter ones (garment.TYPE_LEVEL): a polo is a 3 like
# a button-up, leather sneakers a 3 like chukkas. On a tie, the other one is smarter.
CASUAL = {"base": frozenset({"polo", "t_shirt", "tank"}), "footwear": frozenset({"sneakers"})}


def smartness(item: dict, slot: str) -> tuple[int, bool]:
    return garment.level(item), item.get("type") not in CASUAL.get(slot, ())


def _roles(item: dict) -> list[str]:
    return list(item.get("roles") or [item["category"]])


def smartest(o, wearable: list[dict], packed: set, full: "check.Day", wet: bool):
    """`o` (a funnel.Outfit) with each garment in SLOTS at its smartest. Among equally
    smart garments, a packed one first: no fetch for taste alone. Pairing is the daily
    search's own (funnel.clash, past what `o` already gave up): new shoes take a belt
    that goes with them, or none (Codex review, 2026-12-27: black derbies kept the
    brown belt)."""
    by_id = {i["id"]: i for i in wearable}
    ctx = funnel.Ctx(full, 3, relaxed=frozenset(o.relaxed))
    belts = [None, *(i["id"] for i in wearable if "belt" in _roles(i))]

    def cost(p: dict) -> tuple[int, int]:
        found = check.issues(p, full)
        return len(check.hard(found)), len(found)

    def fitted(p: dict) -> dict | None:
        """These picks, or with a belt that goes; None where nothing makes them pair."""
        if not funnel.clash(ctx, p):
            return p
        if p.get("belt") is None:
            return None
        return next((q for b in belts if not funnel.clash(ctx, q := {**p, "belt": b})), None)

    picks = dict(o.picks)
    now = cost(picks)
    for _ in range(PASSES):
        moved = False
        for slot in SLOTS:
            cur = by_id.get(picks.get(slot) or "")
            if cur is None or (slot == "outer" and check.is_coat(cur)):
                continue
            worn = {v for v in picks.values() if v}
            better = [i for i in wearable if slot in _roles(i) and i["id"] not in worn
                      and not (slot == "outer" and check.is_coat(i))
                      and smartness(i, slot) > smartness(cur, slot)
                      and not (wet and slot == "footwear" and garment.wets_through(i)
                               and not garment.wets_through(cur))]
            better.sort(key=lambda i: (smartness(i, slot), i["id"] in packed, i["id"]), reverse=True)
            for i in better:
                trial = fitted({**picks, slot: i["id"]})
                if trial is not None and (c := cost(trial)) <= now:
                    picks, now, moved = trial, c, True
                    break
        if not moved:
            break
    return dataclasses.replace(o, picks=picks)
