"""
smarten.py — an interview is the office day, made as smart as it can be.

User, 2026-12-27: "interview outfit should match Office day or most smart looking
view ... we should not build additional layers, just simply take office outfit but
make it as smart as possible as a rule." So the interview morning is first dressed as
an office day (tripplan), then each garment it wears is swapped, slot by slot, for the
smartest one owned that plays the same part. The shape never changes: no layer is
added for the occasion — no blazer over a shirt that the office day had no jacket for
— and none is taken away. A coat is swapped only for a coat: where the trip has one
coat (tripplan._trip_coat) it is the only one these garments hold.

A swap is kept only where the morning is no worse for it: no more hard issues (their
rules, warmth, the stacking rules) and none of a new kind but cold, no more issues of
any kind, and no shoes that soak
through on a wet one. Not the cabin: an interview after landing is dressed for first,
as tripplan._short has it.
"""
import dataclasses
import itertools
import math
import time
from typing import NamedTuple

import check
import funnel
import garment

# What is swapped, most seen first: the top, the trousers, the shoes, then the layers
# over the top the office day wore, and the outer layer. Not the undershirt.
SLOTS = ("base", "bottoms", "footwear", "mid", "outer")
OPEN_FRONT = frozenset({"blazer", "cardigan", "waistcoat"})   # over a top, never one
# Each swap makes one garment smarter, so the sweeps end; bounded all the same. A swap
# can free an earlier slot (no shirts with sneakers), so the sweep starts over after one.
MAX_SWAPS = 10
# Kinds a garment level ties with smarter ones (garment.TYPE_LEVEL): a polo is a 3 like
# a button-up, leather sneakers a 3 like chukkas. On a tie, the other one is smarter.
CASUAL = {"base": frozenset({"polo", "t_shirt", "tank"}), "footwear": frozenset({"sneakers"})}


class Morning(NamedTuple):
    """What the swaps need of the morning: rain, the trip so far (id -> mornings since
    worn), and the time.monotonic() by which they stop."""
    wet: bool = False
    ago: dict = {}
    until: float = math.inf


def shown_level(picks: dict, by_id: dict) -> int:
    """How smart a morning looks, in all: the levels of what is seen, coat included —
    the trip's one coat is chosen by it too (tripplan._trip_coat; Codex review,
    2026-12-27: a packed puffer kept the interview from the shirt and blazer)."""
    return sum(garment.level(by_id[i]) for s, i in picks.items() if i in by_id and s in funnel.VISIBLE)


def smartness(item: dict, slot: str) -> tuple[int, bool]:
    return garment.level(item), item.get("type") not in CASUAL.get(slot, ())


def _roles(item: dict) -> list[str]:
    return list(item.get("roles") or [item["category"]])


def smartest(o, wearable: list[dict], packed: set, full: "check.Day", morning: Morning | None = None):
    """`o` (a funnel.Outfit) with each garment in SLOTS at its smartest. Among equally
    smart garments, the one worn longest ago on the trip (`ago`: id -> mornings since;
    Codex review, 2026-12-27: the same wool trousers three mornings running), then a
    packed one: no fetch for taste alone. Pairing is the daily search's own
    (funnel.clash, past what `o` already gave up): new shoes take a belt that goes with
    them, or none (Codex review: black derbies kept the brown belt). Where no single
    swap pairs — no shirt with sneakers, no polo with derbies — two change together,
    the second no less smart than before (a smarter shirt may want another sweater as
    smart as the first; Codex review). It never leaves them without a top: a sweater
    worn as the top is not swapped for a blazer over nothing (tripplan._bare). Stops
    at `until` (time.monotonic()) with what it has."""
    wet, ago, until = morning or Morning()
    by_id = {i["id"]: i for i in wearable}
    ctx = funnel.Ctx(full, 3, relaxed=frozenset(o.relaxed))
    belts = [None, *(i["id"] for i in wearable if "belt" in _roles(i))]

    def cost(p: dict) -> tuple[int, int, int, frozenset]:
        """What the morning goes without (a top, legs — a dress is legs; Codex review:
        a blouse for the dress left them bare), then hard issues, then any issues, and
        which hard issues they are."""
        found = check.issues(p, full)
        mid = by_id.get(p.get("mid") or "") or {}
        onepiece = (by_id.get(p.get("base") or "") or {}).get("group") == "onepiece"
        topless = not p.get("base") and (not mid or mid.get("type") in OPEN_FRONT)
        bare = topless + (not p.get("bottoms") and not onepiece)
        return bare, len(check.hard(found)), len(found), frozenset(check.hard(found))

    def no_worse(c: tuple, now: tuple) -> bool:
        """No more of anything, and no hard issue of a new kind but cold: the search
        serves cold as a last resort, never too hot (funnel._evaluate; Codex review,
        2026-12-27: a warmer shirt traded cold for hot-base)."""
        return c[:3] <= now[:3] and not (c[3] - now[3] - funnel.COLD)

    def fitted(p: dict) -> dict | None:
        """These picks, or with a belt that goes; None where nothing makes them pair."""
        if not funnel.clash(ctx, p):
            return p
        if p.get("belt") is None:
            return None
        return next((q for b in belts if not funnel.clash(ctx, q := {**p, "belt": b})), None)

    def better(p: dict, slot: str, strict: bool = True) -> list[dict]:
        cur = by_id.get(p.get(slot) or "")
        if cur is None:
            return []
        worn = {v for v in p.values() if v}
        out = [i for i in wearable if slot in _roles(i) and i["id"] not in worn
               and (slot != "outer" or check.is_coat(i) == check.is_coat(cur))   # a coat for a coat
               and (smartness(i, slot), not strict) > (smartness(cur, slot), False)   # >, or >= unless strict
               and not (wet and slot == "footwear" and garment.wets_through(i) and not garment.wets_through(cur))]
        out.sort(key=lambda i: (smartness(i, slot), ago.get(i["id"], 99), i["id"] in packed, i["id"]), reverse=True)
        return out

    def swap(p: dict, now: tuple) -> tuple[dict, tuple] | None:
        """The first change that leaves the morning no worse: one garment, else two."""
        for slot in SLOTS:
            for i in better(p, slot):
                if time.monotonic() >= until:
                    return None
                if (t := fitted({**p, slot: i["id"]})) is not None and no_worse(c := cost(t), now):
                    return t, c
        for a, b in itertools.permutations(SLOTS, 2):
            for i, j in itertools.product(better(p, a), better(p, b, strict=False)):
                if time.monotonic() >= until:
                    return None
                if i["id"] != j["id"] and (t := fitted({**p, a: i["id"], b: j["id"]})) is not None \
                        and no_worse(c := cost(t), now):
                    return t, c
        return None

    picks = dict(o.picks)
    now = cost(picks)
    for _ in range(MAX_SWAPS):
        if (step := swap(picks, now)) is None:
            break
        picks, now = step
    return dataclasses.replace(o, picks=picks)
