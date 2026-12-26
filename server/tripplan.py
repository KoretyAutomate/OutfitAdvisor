"""
tripplan.py — a trip's first mornings, dressed by the daily advisor (2026-12-26).

User, on a Tokyo plan: "What kind of recommendation is this?" The same polo three
mornings, a mandarin shirt as the layer over it, cargo trousers every day of a
business trip. The plan was written by the packing model in the same reply as the
list, and the server only checked that each garment was packed and in its slot —
nothing judged it the way every daily outfit is judged. And: "Check if it's reading
job interview associated with an office tour and a dinner." It was not.

Now each morning goes through the daily advice's own search (funnel.search, which
only returns outfits check.issues passes), dressed to what the day is FOR:

    the day's events (the phone's kinds) > a travel day > the trip's type and styles

from the PACKED garments, rotated (a top worn the planned day before is strongly
down, as yesterday's is in the daily advice). Where the packed garments would give up
more than the whole closet would — no interview-grade trousers packed — the closet's
answer wins and its garments join the pack.

PRIVACY: the phone sends a day's KIND only ("interview"), never an event's title.
"""
import datetime as dt
import math
import time
from dataclasses import dataclass

import check
import engine
import funnel
import garment
import picks as pk
import scale
import style
from llm import log
from vocab import CATEGORIES, NON_SLOT_TYPES

PLAN_DAYS = 3        # the first mornings laid out
SEARCH_S = 8.0       # one search's budget at most
# Every search of a request stops by this long after the request began: the phone gives
# up at 120 s, and the weather and the packing model come first (Codex review, 2026-12-26).
# The best plan found by then is served; a morning with nothing found is left out.
PLAN_BY_S = 105.0

# What a day is for -> (dress level 1-5, occasion for the funnel's band, words for the list).
# "office" keeps every visible garment at the level (funnel.band); "" allows a step either way.
KINDS = {
    "formal": (5, "", "a formal event"),
    "interview": (4, "office", "an interview"),
    "work": (3, "office", "meetings"),
    "dinner": (3, "", "a dinner out"),
}
TRAVEL = (2, "", "travel")
TAILORED = frozenset({"blazer"})   # vocab's "Blazer / suit jacket": what an interview wears


@dataclass(frozen=True)
class Need:
    level: int
    occasion: str
    why: tuple          # what the day is dressed for, in words, for the list and the phone
    travel: bool = False


def day_needs(dates: list[str], occasions: list[dict], trip_type: str, styles: list[str],
              travel_dates: set[str]) -> list[Need]:
    """What each date must be dressed for. The highest level among the day's events
    wins; with none, a travel day is comfortable and any other day takes the trip's
    register (a business trip is an office day)."""
    by_date: dict[str, list[str]] = {}
    for o in occasions:
        if o.get("kind") in KINDS and str(o.get("date")) in dates:
            by_date.setdefault(str(o["date"]), []).append(o["kind"])
    out = []
    for d in dates:
        kinds = sorted(set(by_date.get(d, ())), key=lambda k: -KINDS[k][0])
        travel = d in travel_dates
        if kinds:
            level, occ, _ = KINDS[kinds[0]]
            out.append(Need(level, occ, tuple(KINDS[k][2] for k in kinds), travel))
        elif travel:
            out.append(Need(TRAVEL[0], TRAVEL[1], (TRAVEL[2],), True))
        elif trip_type == "business":
            out.append(Need(*KINDS["work"][:2], ()))
        else:
            first = styles[0] if styles else "casual"
            out.append(Need({"active": 1, "smart": 3}.get(first, 2), "", ()))
    return out


def _weather(d: dict) -> dict:
    """A trip day as the daily advice's weather: dressed for its low through its high."""
    return {**d, "planLo": d["lo"], "planHi": d["hi"], "swing": d["hi"] - d["lo"]}


def _look(need: Need, gender: str, t0: float) -> style.Look:
    sty = "smart" if need.level >= 3 else "casual"
    return style.Look(sty, gender, need.occasion, t0=t0)


def _best(w: dict, items: list[dict], need: Need, ctx: tuple,
          prefer: set | frozenset = frozenset()) -> list:
    """The daily advice's top tier for this morning from these garments (funnel.K at
    most, the ones it would offer its chooser), or none.
    `prefer`: garments to choose on a tie, as a habit is (funnel.priority_for) — the
    packed ones, when the whole closet is searched."""
    user_rules, gender, ago, until = ctx
    t0 = time.monotonic()
    if not items or t0 >= until:
        return []
    wd = pk._index([{**i, "_ago": ago.get(i["id"])} for i in items])
    habits = tuple({"slot": r, "id": i["id"]} for i in items if i["id"] in prefer
                   for r in i.get("roles") or [i["category"]])
    day = check.Day.of(w, wd, pk.Prefs(rules=tuple(user_rules), prefers=habits, look=_look(need, gender, t0)))
    # Never above the office's 3 as the search's own target: no shirt is a 4, and at 4
    # the search wore a blazer over nothing rather than over a shirt a step below
    # (2026-12-26; funnel.target_level's T-shirt under a sweater). A higher event is
    # dressed by what it may choose from (_at_level).
    result = funnel.search(funnel.Ctx(day, min(need.level, 3), deadline=min(t0 + SEARCH_S, until)))
    return list(result.outfits)


def _short(o: "funnel.Outfit", need: Need, ctx: tuple) -> tuple:
    """How an outfit falls short, worst first. `ctx`: (_at_level's ids, the garments
    by id, the morning's coldest felt hour, a wet morning with a dry pair owned). What
    the morning goes out without (_bare); a hard issue (cold included: funnel._evaluate's
    tier 2-3, a hard issue counted in rank[1], or summer legs, which the search's last
    resort serves as fine when the garments it was given have nothing warmer — the
    closet may); then, on a day with an event, how far it falls below the event's level
    (_below); then wet feet, judged against the WHOLE wardrobe — a search of the
    suitcase alone cannot see the boots at home and calls its mesh pair fine (Codex
    review, 2026-12-26); then the rest of the weather tier (out of season, no knit under
    the coat: rank[0], [3]) and the layers short of the day ([6])."""
    at_level, by_id, plan, dry_owned = ctx
    legs = any(scale.too_cold_for_legs(by_id[i], plan) for s, i in o.picks.items()
               if i in by_id and (s == "bottoms" or (s == "base" and by_id[i].get("group") == "onepiece")))
    hard = o.rank[0] >= 2 or o.rank[1] > 0 or legs
    below = _below(o.picks, need, at_level, by_id) if _event(need) else 0
    wet = dry_owned and garment.wets_through(by_id.get(o.picks.get("footwear")) or {})
    return _bare(o.picks, by_id), hard, below, wet, o.rank[0], o.rank[3], o.rank[6]


def _below(p: dict, need: Need, at_level: set, by_id: dict) -> int:
    """Shown garments under the event's level; at a 4 and above, also no tailored
    jacket where they own one at the level (an interview in a shirt and a coat)."""
    n = sum(1 for s, i in p.items() if i and s in funnel.VISIBLE and i not in at_level)
    jacket = any((by_id.get(i) or {}).get("type") in TAILORED for i in at_level)
    worn = any((by_id.get(p.get(s)) or {}).get("type") in TAILORED for s in ("mid", "outer"))
    return n + (need.level >= 4 and jacket and not worn)


def _bare(p: dict, by_id: dict) -> int:
    """What a morning goes out without: shoes, legs (a dress is legs), a top (a layer
    worn as one counts). The search serves a morning without what its garments cannot
    fill — a suitcase with no trousers at an interview's level — and the closet must
    then be asked (2026-12-26: an interview of a shirt and a coat)."""
    onepiece = (by_id.get(p.get("base")) or {}).get("group") == "onepiece"
    return (not p.get("footwear")) + (not p.get("bottoms") and not onepiece) + (not (p.get("base") or p.get("mid")))


def _event(need: Need) -> bool:
    """A day with something on — a travel day too, when the interview is the evening
    after landing (Codex review, 2026-12-26); a day of travel alone is not one."""
    return bool(need.why) and need.why != (TRAVEL[2],)


def _at_level(items: list[dict], need: Need) -> list[dict]:
    """On an event day, each visible slot keeps only its garments at the event's level
    (funnel.band at its narrowest) where it has any, else those a step below: the daily
    search puts a knit under the coat before the level, and an interview lost its blazer
    to a sweater (2026-12-26). No shirt is a 4, so the shirts stay. Elsewhere, everything."""
    if not _event(need):
        return items

    def floor(cat: str, widen: int) -> int:
        return funnel.band(cat, need.level, "office", widen)[0]
    has = {i["category"] for i in items if i["category"] in funnel.VISIBLE
           and garment.level(i) >= floor(i["category"], 0)}
    return [i for i in items if i["category"] not in funnel.VISIBLE
            or garment.level(i) >= floor(i["category"], 0 if i["category"] in has else 1)]


def _dress(w: dict, wearable: list[dict], packed: set, need: Need, ctx: tuple) -> "funnel.Outfit | None":
    """The morning's outfit: the suitcase first, the closet only where it falls short
    (_short) and only if it does strictly better — never for taste alone, or a second
    coat goes "for travel". On an event day, both at the event's level first."""
    best = None
    top = _at_level(wearable, need)
    dry_owned = garment.wet(w) and any(i["category"] == "footwear" and not garment.wets_through(i) for i in wearable)
    judge = ({i["id"] for i in top}, {i["id"]: i for i in wearable}, engine.plan_temp(w), dry_owned)
    for pool in _distinct([top, wearable] if _event(need) else [top]):
        for whole in (False, True):
            for o in _best(w, pool if whole else [i for i in pool if i["id"] in packed], need, ctx,
                           packed if whole else frozenset()):
                if best is None or _short(o, need, judge) < _short(best, need, judge):
                    best = o
            if best is not None and not any(_short(best, need, judge)):
                return best
    return best


def _distinct(pools: list[list[dict]]) -> list[list[dict]]:
    """The pools in order, a pool the same as the one before it dropped."""
    out: list[list[dict]] = []
    for p in pools:
        if not out or [i["id"] for i in p] != [i["id"] for i in out[-1]]:
            out.append(p)
    return out


def dress_mornings(days: list[dict], needs: list[Need], items: list[dict], pack: list[dict],
                   who: tuple, until: float = math.inf) -> list[dict]:
    """The first mornings, one per need, in date order. `pack` gains any garment of
    the closet a morning needed (with why). `who`: (their rules, gender). `until`: the
    time.monotonic() by which every search stops (PLAN_BY_S after the request began).
    A morning nothing can dress in time is left out rather than invented."""
    user_rules, gender = who
    wearable = [i for i in items if i.get("type") not in NON_SLOT_TYPES]
    by_id = {i["id"]: i for i in wearable}
    ago: dict[str, int] = {}
    out = []
    for d, need in zip(days, needs, strict=False):
        w = _weather(d)
        packed = {p["id"] for p in pack}
        ctx = (user_rules, gender, ago, until)
        mine = _dress(w, wearable, packed, need, ctx)
        if mine is None:
            log.info("trip plan: nothing dresses a morning")
            continue
        why = "for " + " and ".join(need.why) if need.why else "to complete a planned morning"
        for iid in dict.fromkeys(v for v in mine.picks.values() if v):
            if iid not in packed and iid in by_id:
                it = by_id[iid]
                pack.append({"id": iid, "category": it["category"], "label": it["label"], "qty": 1, "why": why})
        # Rotation: what this morning wore is "yesterday" tomorrow (funnel.priority_for).
        ago = {k: v + 1 for k, v in ago.items()}
        ago.update({v: 1 for v in mine.picks.values() if v})
        out.append({"date": d["date"], "travel": need.travel, "for": list(need.why),
                    "picks": {s: mine.picks.get(s) for s in CATEGORIES}})
    return out


def prompt_line(dates: list[str], needs: list[Need]) -> str:
    """The days' occasions for the packing model, so the list holds what they need."""
    lines = [f"{d}: {', '.join(n.why)} — dress level {n.level} of 5"
             for d, n in zip(dates, needs, strict=True) if n.why and not (n.travel and n.why == (TRAVEL[2],))]
    return ("ON THE TRIP (pack an outfit for each):\n" + "\n".join(lines) + "\n") if lines else ""


def travel_dates(start: str, end: str, travel: bool, started: bool) -> set[str]:
    """The days spent in a cabin: the first (unless already there) and the last."""
    return set() if not travel else {end} | (set() if started else {start})


def needs_for(days: list[dict], trip: tuple, occasions: list[dict], travel: tuple) -> tuple[list[Need], str]:
    """(the planned mornings' needs, the prompt's ON THE TRIP line). `trip`: (its
    first and last ISO dates, its type, its styles); `travel`: (travel, started)."""
    (first, last), kind, styles = trip
    d0, d1 = dt.date.fromisoformat(first), dt.date.fromisoformat(last)
    dates = [(d0 + dt.timedelta(days=n)).isoformat() for n in range((d1 - d0).days + 1)]
    all_needs = day_needs(dates, occasions, kind, styles, travel_dates(first, last, *travel))
    by_date = dict(zip(dates, all_needs, strict=True))
    planned = [by_date.get(d["date"]) or Need(*KINDS["work"][:2], ()) for d in days[:PLAN_DAYS]]
    return planned, prompt_line(dates, all_needs)
