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
import funnel
import garment
import picks as pk
import planpack
import smarten
import style
from llm import log
from vocab import CATEGORIES, NON_SLOT_TYPES

PLAN_DAYS = 3        # the first mornings laid out
MAX_COATS = 4        # the coats tried for a short trip's one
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
TOPS = ("inner", "base", "mid")   # what the cabin search decides on a travel morning
# What a morning should not repeat from the day before: the shown tops, and the
# trousers (user, 2026-12-27: "One pants is also an issue").
REPEATS = ("base", "mid", "bottoms")
# At an interview's level, the kinds a level ties with smarter ones (garment.TYPE_LEVEL
# calls a polo a 3 like a button-up, leather sneakers a 3 like chukkas): left out where
# the same slot has another (user, 2026-12-27: an interview in a polo and sneakers, the
# button-up and the boots packed).
CASUAL_KINDS = smarten.CASUAL
COMFORT = (0, 1, 2, 5, 6)   # _short's bare, hard, topless, cold on board, wet feet
# A day of travel alone is relaxed (user, 2026-12-27: "Transit day doesn't need to be
# formal"): the button-up makes way for a tee or a polo where one is owned.
DRESSY_KINDS = {"base": frozenset({"shirt", "blouse"})}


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


CABIN_C = 20   # a plane or a long train's cabin, as the packing prompt has told the model since 2026-09-07
# How the cabin feels after hours sitting still, the coat in the overhead bin: colder
# than its air (user, 2026-12-27: "Airplanes are usually cold and need a solution").
CABIN_FELT_C = 16
CABIN_OFF = frozenset({"hot-mid"})   # what a travel morning may be at the destination: a sweater that comes off


def _weather(d: dict, travel: bool = False) -> dict:
    """A trip day as the daily advice's weather: dressed for its low through its high.
    A travel day's low is also the cabin's — hours sitting at about 20C — so a hot
    destination still gets a layer that comes off, and the high is still the arrival's
    (user, 2026-09-07; Codex review, 2026-12-26: a T-shirt and shorts for a flight)."""
    lo = min(d["lo"], CABIN_C) if travel else d["lo"]
    return {**d, "planLo": lo, "planHi": d["hi"], "swing": d["hi"] - lo}


def _look(need: Need, gender: str, t0: float) -> style.Look:
    sty = "smart" if need.level >= 3 else "casual"
    return style.Look(sty, gender, need.occasion, t0=t0)


def _best(w: dict, items: list[dict], need: Need, ctx: tuple,
          prefer: set | frozenset = frozenset(), cabin: bool = False) -> list:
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
    # (2026-12-26). A higher event is dressed by what it may choose from (_at_level,
    # _searchable).
    result = funnel.search(funnel.Ctx(day, min(need.level, 3), deadline=min(t0 + SEARCH_S, until)))
    if not cabin or time.monotonic() >= until:
        return list(result.outfits)
    prefs = pk.Prefs(rules=tuple(user_rules), prefers=habits, look=_look(need, gender, t0))
    on_board = check.Day.of(_cabin_weather(w), wd, prefs)
    # The cabin searched for itself, coats in the overhead bin: its own top tier is warm
    # on board, whatever the destination's four were (Codex review, 2026-12-27: four
    # polos filled it and no sweater goes over a polo). Its tops go with each
    # destination outfit's coat, legs and shoes — the shoes walk out into the arrival's
    # rain (Codex review); a cardigan it chose as the outer layer stays.
    seated = check.Day.of(_cabin_weather(w), pk._index([i for i in wd.by_item.values() if not check.is_coat(i)]), prefs)
    cab = funnel.search(funnel.Ctx(seated, min(need.level, 3), deadline=min(time.monotonic() + SEARCH_S, until)))
    # And with the cabin's own trousers too: shorts for a hot arrival are cold legs on
    # board (Codex review, 2026-12-27).
    dressed = []
    for co in cab.outfits:
        for d in result.outfits:
            m = _merge(d.picks, co.picks, wd.by_item)
            for p in (m, {**m, "bottoms": co.picks.get("bottoms")}):
                dressed.append(funnel.Outfit(p, co.score, co.found, co.shape, co.relaxed))
    return list(result.outfits) + _cabin_layers([*result.outfits, *dressed], (day, on_board), min(need.level, 3),
                                                until)


def _merge(dest: dict, seat: dict, by_item: dict) -> dict:
    """The cabin's tops on the destination's coat, legs and shoes. A dress is its own
    legs: one chosen for the cabin takes the trousers off, and separates chosen for the
    cabin over a destination dress bring their own (Codex review, 2026-12-27)."""
    out = {**dest, **{s: seat.get(s) for s in TOPS}, **({"outer": seat["outer"]} if seat.get("outer") else {})}
    def dress(p: dict) -> bool:
        return (by_item.get(p.get("base")) or {}).get("group") == "onepiece"
    if dress(seat):
        out["bottoms"] = None
    elif dress(dest):
        out["bottoms"] = seat.get("bottoms")
    return out


def _cabin_weather(w: dict) -> dict:
    """The cabin as a day: felt CABIN_FELT_C throughout. The rain and snow stay the
    destination's: the shoes worn on board walk out into it (Codex review)."""
    return _weather({**w, "lo": CABIN_FELT_C, "hi": CABIN_FELT_C})


def _cabin_layers(outfits, days: tuple, target: int, until: float = math.inf) -> list:
    """On a travel day, each outfit with each other sweater as its mid layer — added
    under the coat, or in place of the one it has. The search ranks for the
    destination and calls the knit unneeded at 6-12C under a coat; on board the coat
    comes off (Codex review, 2026-12-27). Each variant goes through the search's own
    filters and judgement: the garment's band and heat (funnel._keeps), the pairing
    rules, and a rank of its own (funnel._evaluate) — not the outfit's carried over.
    The sweater's warmth is the cabin's to judge, not the arrival's: it comes off
    after landing (Codex review: a warm sweater was ruled out at 24-30C)."""
    day, on_board = days
    out: list = []
    for o in outfits:
        # The request's time is shared (PLAN_BY_S): past it, what is found stands.
        if time.monotonic() >= until:
            break
        c = funnel.Ctx(day, target, frozenset(o.relaxed), deadline=until)
        cc = funnel.Ctx(on_board, target, frozenset(o.relaxed), deadline=until)
        priority = funnel.priority_for(c)
        today = frozenset(r for i in day.wd.by_item.values() for r in i.get("roles") or [i["category"]])
        # The outfit as it is (a cabin outfit under the destination's coat), then with
        # each other sweater as its mid.
        picks = {s: i for s, i in o.picks.items() if s in CATEGORIES}
        shape = tuple(s for s in ("base", "mid", "outer") if picks.get(s))
        if o.rank == () and funnel.clash(c, picks) is None:
            out += funnel._evaluate(c, [(shape, picks)], priority, today) or funnel._evaluate(cc, [(shape, picks)],
                                                                                               priority, today)
        for iid, it in day.wd.by_item.items():
            if iid in o.picks.values() or "mid" not in (it.get("roles") or [it["category"]]) or check.is_coat(it):
                continue
            if funnel._keeps(cc, "mid", iid, funnel._widen(cc)) is not None:
                continue
            picks = {s: i for s, i in o.picks.items() if s in CATEGORIES}
            picks["mid"] = iid
            shape = tuple(s for s in ("base", "mid", "outer") if picks.get(s))
            if funnel.clash(c, picks) is None:
                out += (funnel._evaluate(c, [(shape, picks)], priority, today)
                        or funnel._evaluate(cc, [(shape, picks)], priority, today))
    return out


def _short(o: "funnel.Outfit", need: Need, ctx: tuple) -> tuple:
    """How an outfit falls short, worst first. `ctx`: (_at_level's (slot, id)s, the garments
    by id, a wet morning with a dry pair owned, the day as check.Day sees it over the
    whole wardrobe, yesterday's garments, the cabin on a travel day). What the morning
    goes out without (_bare); a hard issue (cold included: funnel._evaluate's tier
    2-3, rank[1], or check.issues over the whole wardrobe); then, on a day with an
    event, how far it falls below the event's level (_below: how many, then by how
    much) — an interview after landing is dressed for, warmth on board after it (Codex
    review, 2026-12-27); cold in the cabin with the coat off; then wet feet, judged
    against the WHOLE wardrobe — a search of the suitcase alone cannot see the boots
    at home and calls its mesh pair fine (Codex review, 2026-12-26); then the rest of
    the weather tier (out of season, no knit under the coat: rank[0], [3]), the layers
    short of the day ([6]), and yesterday's shirt or sweater again, then any earlier
    day's. No shirt or tee where one could go comes right after the hard issues."""
    at_level, by_id, dry_owned, full, ago, cabin = ctx
    # The daily check against EVERYTHING they own: what a search of the suitcase calls an
    # unavoidable gap — no knit, summer legs, no snow boots — is a hard issue when home
    # has the answer (Codex review, 2026-12-26; the search's last resort even serves
    # summer legs as fine when the garments it was given have nothing warmer).
    # On a travel day the sweater is the cabin's, off after landing: its heat at the
    # destination is no fault.
    # Only where a top stays on under it once it comes off (Codex review).
    # A cardigan worn as the outer layer comes off as a sweater does; a coat is not one.
    knit_outer = o.picks.get("outer") and not check.is_coat(by_id.get(o.picks["outer"]) or {})
    off = (CABIN_OFF | ({"hot-outer"} if knit_outer else set())) if cabin is not None and o.picks.get("base") \
        else frozenset()
    hard = o.rank[0] >= 2 or o.rank[1] > 0 or bool(check.hard(check.issues(o.picks, full)) - off)
    below, depth = _below(o.picks, need, at_level, by_id) if _event(need) else (0, 0)
    coat = check.is_coat(by_id.get(o.picks.get("outer")) or {})
    cold_seat = cabin is not None and _cold_on_board(o.picks, cabin, by_id)
    wet = dry_owned and garment.wets_through(by_id.get(o.picks.get("footwear")) or {})
    # Last: yesterday's shirt or sweater again. Not a fault of the morning — but where
    # home has another as good, a second sweater is worth the suitcase room (user,
    # 2026-12-27: "Why is the sweater the same for all of the days?").
    # A cardigan worn as the outer layer is knitwear seen all day, a coat is not (Codex review).
    shown = [s for s in (*REPEATS, "outer") if s != "outer" or not coat]
    repeat = sum(ago.get(o.picks.get(s)) == 1 for s in shown)
    # Then any earlier morning's (user, 2026-12-27: "Make sure the same outfit is not
    # recommended twice" — the first travel day's outfit again on the last).
    again = sum(o.picks.get(s) in ago for s in shown)
    # No shirt or tee while one at home could go: a sweater straight over the undershirt
    # is the trip's own making — a relaxed travel day sets the shirts aside, and the
    # daily advice puts a top under it (user, 2026-12-27: "What even happened to the
    # standard rule?"). After the hard issues: a top that breaks a rule is no fix.
    topless = not o.picks.get("base") and full.owns_for("base", o.picks)
    return (_bare(o.picks, by_id), hard, topless, below, depth, cold_seat, wet, o.rank[0], o.rank[3], o.rank[6],
            repeat, again)


def _cold_on_board(picks: dict, cabin: "check.Day", by_id: dict) -> bool:
    """A travel morning in the cabin with the coat off — only a coat comes off, a
    cardigan worn as the outer layer stays on — is cold there. Cold only (funnel.COLD):
    boots too warm for the cabin are no reason to wear mesh trainers into the rain
    (Codex review, 2026-12-27)."""
    seat = {**picks, "outer": None} if check.is_coat(by_id.get(picks.get("outer")) or {}) else picks
    return any(i.hard and i.kind in funnel.COLD for i in check.issues(seat, cabin))


def _below(p: dict, need: Need, at_level: set, by_id: dict) -> tuple[int, int]:
    """Shown garments under the event's level — at a 4 and above, a missing tailored
    jacket they own at the level counts as one (an interview in a shirt and a coat) —
    then how FAR under, in levels: when the level-5 shoes cannot go, the derbies one
    level short beat the sneakers two short (Codex review, 2026-12-26)."""
    visible = [(s, i, by_id.get(i) or {}) for s, i in p.items() if i and s in funnel.VISIBLE]
    jacket = any((by_id.get(i) or {}).get("type") in TAILORED for _, i in at_level)
    worn = any((by_id.get(p.get(s)) or {}).get("type") in TAILORED for s in ("mid", "outer"))
    # Depth over EVERY garment shown, against the event's own floor: where nothing owned
    # reaches even a step below, _at_level lets the whole slot in, and sandals and
    # sneakers must still differ (Codex review, 2026-12-26).
    depth = sum(max(0, funnel.band(s, need.level, "office", 0)[0] - garment.level(g)) for s, _, g in visible if g)
    # By slot and id: a polo kept as a mid but out of the base is below it as a base
    # (Codex review, 2026-12-27).
    return sum((s, i) not in at_level for s, i, _ in visible) + (need.level >= 4 and jacket and not worn), depth


def _bare(p: dict, by_id: dict) -> int:
    """What a morning goes out without: shoes, legs (a dress is legs), a top (a knit
    worn as one counts, a blazer does not — it goes over a shirt; Codex review,
    2026-12-26). The search serves a morning without what its garments cannot fill — a
    suitcase with no trousers at an interview's level — and the closet must then be
    asked (2026-12-26: an interview of a shirt and a coat)."""
    onepiece = (by_id.get(p.get("base")) or {}).get("group") == "onepiece"
    knit_top = p.get("mid") and (by_id.get(p["mid"]) or {}).get("type") not in TAILORED
    return (not p.get("footwear")) + (not p.get("bottoms") and not onepiece) + (not (p.get("base") or knit_top))


def _event(need: Need) -> bool:
    """A day held to a dress level: something on — a travel day too, when the interview
    is the evening after landing — or an office day of a business trip, calendar or not
    (Codex review, 2026-12-26: packed cargo trousers on a business morning while chinos
    stayed home). A day of travel alone, or a day off, is not."""
    if need.why == (TRAVEL[2],):
        return False
    return bool(need.why) or need.occasion == "office"


def _at_level(items: list[dict], need: Need, wet: bool = False, packed: set | frozenset | None = None) -> list[dict]:
    """On a day held to a level, each visible ROLE keeps only the garments at the
    event's level (funnel.band at its narrowest) where any can play it, else those a
    step below, else all of them — the daily search puts a knit under the coat before
    the level, and an interview lost its blazer to a sweater (2026-12-26). By role, not
    filing: a blazer filed as outerwear is still the mid layer over a shirt (Codex
    review, 2026-12-26). A garment keeps the roles it qualifies for and is dropped when
    none is left; no shirt is a 4, so the shirts stay. Elsewhere, everything."""
    if need.why == (TRAVEL[2],):
        # Only for a relaxed top in the suitcase: a tee fetched from home to stand in for
        # the packed shirts is suitcase room spent on taste.
        return _make_way(items, DRESSY_KINDS, lambda i: packed is None or i["id"] in packed)
    if not _event(need):
        return items

    def floor(role: str, widen: int) -> int:
        return funnel.band(role, need.level, "office", widen)[0]

    def roles(i: dict) -> list[str]:
        return list(i.get("roles") or [i["category"]])
    floors = {}
    for role in funnel.VISIBLE:
        levels = [garment.level(i) for i in items if role in roles(i)]
        floors[role] = next((floor(role, k) for k in (0, 1) if any(v >= floor(role, k) for v in levels)), -99)
    out = []
    for i in items:
        ok = [r for r in roles(i) if r not in funnel.VISIBLE or garment.level(i) >= floors[r]]
        if ok:
            out.append(i if ok == roles(i) else {**i, "roles": ok, "category": i["category"] if i["category"] in ok
                                                 else ok[0]})
    # On a wet day the shoes are the weather's to choose: dry sneakers stay a choice
    # (Codex review, 2026-12-27: suede chukkas into the rain).
    kinds = {k: v for k, v in CASUAL_KINDS.items() if not (wet and k == "footwear")}
    return _make_way(out, kinds, lambda i: True, up=True) if need.level >= 4 else out


def _roles(i: dict) -> list[str]:
    return list(i.get("roles") or [i["category"]])


def _allowed(items: list[dict]) -> set[tuple[str, str]]:
    """Each (slot, id) these garments may be worn as."""
    return {(r, i["id"]) for i in items for r in _roles(i)}


def _make_way(items: list[dict], kinds: dict, fit, up: bool = False) -> list[dict]:
    """`kinds` out of their slot where another garment of the day (`fit`) can play it:
    sandals are no reason to leave the sneakers home."""
    out = items
    for role, gone in kinds.items():
        others = [garment.level(i) for i in out if role in _roles(i) and i.get("type") not in gone and fit(i)]
        if not others:
            continue
        # Dressed up, for one at least as smart; dressed down, for one no dressier: a
        # formal dress is no relaxed travel top (Codex review, 2026-12-27).
        bar = max(others) if up else min(others)
        kept = []
        for i in out:
            lvl = garment.level(i)
            ok = [r for r in _roles(i) if r != role or i.get("type") not in gone or (lvl > bar if up else lvl < bar)]
            if ok:
                kept.append(i if ok == _roles(i) else {**i, "roles": ok, "category": i["category"]
                                                       if i["category"] in ok else ok[0]})
        out = kept
    return out


def _dress(w: dict, wearable: list[dict], packed: set, need: Need, ctx: tuple) -> "funnel.Outfit | None":
    """The morning's outfit: the suitcase first, the closet only where it falls short
    (_short) and only if it does strictly better — never for taste alone, or a second
    coat goes "for travel". On an event day, both at the event's level first."""
    best = None
    # An interview is the office day at its smartest, no layer added (user, 2026-12-27; smarten.py).
    smart = need.occasion == "office" and need.level > KINDS["work"][0]
    need = Need(KINDS["work"][0], "office", need.why, need.travel) if smart else need
    top = _at_level(wearable, need, garment.wet(w), packed)
    dry_owned = garment.wet(w) and any(i["category"] == "footwear" and not garment.wets_through(i) for i in wearable)
    user_rules, gender = ctx[0], ctx[1]
    look = _look(need, gender, time.monotonic())
    full = check.Day.of(w, pk._index(wearable), pk.Prefs(rules=tuple(user_rules), look=look))
    cabin = None if not need.travel else check.Day.of(_cabin_weather(w), pk._index(wearable),
                                                      pk.Prefs(rules=tuple(user_rules), look=look))
    judge = (_allowed(top), {i["id"]: i for i in wearable}, dry_owned, full, ctx[2], cabin)
    morning = smarten.Morning(garment.wet(w), *ctx[2:4])
    # The suitcase; then it plus the shirts and sweaters at home, where a repeat is
    # mended without bringing trousers and shoes along; then the whole closet.
    for pool in _distinct([top, wearable]):
        # Off an event day the wider pool is only a fallback, for a relaxed travel day
        # whose tee their rules rule out or that leaves them cold: relaxed is never worth
        # a comfort fault (Codex review, 2026-12-27).
        if best is not None and not _event(need) and not any(_short(best, need, judge)[k] for k in COMFORT):
            break
        pool = _searchable(pool, need)
        suitcase = [i for i in pool if i["id"] in packed]
        # By what it can be worn as: a cardigan filed as outer is still a mid (Codex review).
        tops = [i for i in pool if i["id"] in packed or set(i.get("roles") or [i["category"]]) & set(REPEATS)
                or ("outer" in (i.get("roles") or [i["category"]]) and not check.is_coat(i))]
        for reach, prefer in ((suitcase, frozenset()), (tops, packed), (pool, packed)):
            for o in _best(w, reach, need, ctx, prefer, cabin=judge[5] is not None):
                if best is None or _short(o, need, judge) < _short(best, need, judge):
                    best = o
            if best is not None and not any(_short(best, need, judge)):
                return smarten.smartest(best, wearable, packed, full, morning) if smart else best
    return smarten.smartest(best, wearable, packed, full, morning) if smart and best else best


def _searchable(items: list[dict], need: Need) -> list[dict]:
    """The garments as the search at 3 is shown them: on a day held to a 4 or 5, a
    garment above 4 is shown as a 4, or the 3's band leaves the dinner jacket out and a
    mild evening finds a jacketless outfit first (Codex review, 2026-12-26). Judged at
    its own level all the same (_short reads the garments as owned)."""
    if not _event(need) or need.level < 4:
        return items
    return [{**i, "level": 4} if garment.level(i) > 4 else i for i in items]


def _distinct(pools: list[list[dict]]) -> list[list[dict]]:
    """The pools in order, a pool the same as the one before it dropped — the same
    garments AS WORN: _at_level can narrow a garment's roles and keep its id, and that
    pool is not the unrestricted one (Codex review, 2026-12-26)."""
    out: list[list[dict]] = []
    for p in pools:
        if not out or p != out[-1]:
            out.append(p)
    return out


def dress_mornings(days: list[dict], needs: list[Need], items: list[dict], pack: list[dict],
                   who: tuple, until: float = math.inf) -> list[dict]:
    """The first mornings, one per need, in date order. `pack` gains any garment of
    the closet a morning needed (with why). `who`: (their rules, gender[, the trip's
    length in days]). `until`: the time.monotonic() by which every search stops
    (PLAN_BY_S after the request began). A morning nothing can dress in time is left
    out rather than invented.

    A trip whose every day is planned takes one coat (user, 2026-12-27: "Multiple Outer
    doesn't make sense ... limit to one outer for this kind of short trip"): chosen by
    the most demanding morning — the highest dress level, then the coldest — worn on
    every planned morning, and any other coat leaves the list. A longer trip keeps its
    coats: days not planned here cannot be judged (Codex review: a cold last day)."""
    user_rules, gender, *rest = who
    short = bool(rest) and 0 < rest[0] <= min(len(days), len(needs))
    wearable = [i for i in items if i.get("type") not in NON_SLOT_TYPES]
    by_id = {i["id"]: i for i in wearable}
    coat, ready = None, {}
    if short and needs:
        k = max(range(min(len(days), len(needs))), key=lambda n: (needs[n].level, -days[n]["lo"]))
        first = _dress(_weather(days[k], needs[k].travel), wearable, {p["id"] for p in pack}, needs[k],
                       (user_rules, gender, {}, until))
        coat, ready = _trip_coat(days, needs, wearable, {p["id"] for p in pack}, (who, until, _coat_of(first, by_id)))
        # No trial finished, or one coat owned: the morning already dressed still stands.
        if not ready and first is not None and coat in (None, _coat_of(first, by_id)):
            ready = {k: first}
    ago: dict[str, int] = {}
    out = []
    for n, (d, need) in enumerate(zip(days, needs, strict=False)):
        w = _weather(d, need.travel)
        packed = {p["id"] for p in pack}
        ctx = (user_rules, gender, ago, until)
        # Out of time, a morning the coat's own trial dressed is still worn (Codex review).
        mine = _dress(w, _one_coat(wearable, coat), packed, need, ctx) or ready.get(n)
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
    # Only once the trip's coat is in the suitcase are the others taken out.
    if coat is not None and any(p["id"] == coat for p in pack):
        # One coat, one of it: a model's qty 2 is still two coats (Codex review).
        pack[:] = [{**p, "qty": 1} if p["id"] == coat else p for p in pack
                   if p["id"] == coat or not check.is_coat(by_id.get(p["id"]) or {})]
    return out


def mornings(days: list[dict], needs: list[Need], items: list[dict], pack: list[dict], who: tuple,
             budget: tuple) -> tuple[list[dict], str]:
    """dress_mornings, the text told of a coat left home (Codex review, 2026-12-27), and on a
    forecast trip planned whole the list matched to the plan. `budget`: (until, the text, weather mode)."""
    until, text, mode = budget
    by_id = {i["id"]: i for i in items}

    def coats() -> dict:
        return {p["id"]: p for p in pack if check.is_coat(by_id.get(p["id"]) or {})}
    before = coats()
    plan = dress_mornings(days, needs, items, pack, who, until)
    kept, left = coats(), [p["label"] for i, p in before.items() if i not in coats()]
    text = planpack.match(plan, pack, text, by_id) if planpack.covers(plan, (who[2:] or [0])[0], mode) else text
    if left and kept and text:
        text = (f"• One coat for this trip: {next(iter(kept.values()))['label']}. "
                f"Left at home: {', '.join(left)}.\n{text}")
    return plan, text


def _trip_coat(days: list[dict], needs: list[Need], wearable: list[dict], packed: set, ctx: tuple) -> tuple:
    """The one coat for the trip: each coat owned (MAX_COATS at most, the favourite
    first) worn on every planned morning, and the one leaving the fewest hard issues —
    judged over the whole wardrobe — wins; a tie goes to the favourite, the coat the
    most demanding morning chose. A snowy second day needs the waterproof coat the dry
    first would not have picked (Codex review, 2026-12-27). Returns the coat and the
    mornings its trial dressed, by index — or None when no trial finished in time,
    and the suitcase is then left as it is."""
    who, until, favourite = ctx
    user_rules, gender = who[0], who[1]
    owned = [i["id"] for i in wearable if check.is_coat(i)]
    if len(owned) < 2:
        return favourite, {}
    cands = ([favourite] if favourite else []) + [c for c in owned if c != favourite]

    by_id = {i["id"]: i for i in wearable}

    def trial(c: str) -> tuple[tuple[int, int], dict] | None:
        # Dressed in order with rotation, as the plan is: its mornings may be served.
        n, outs, ago, smart = 0, {}, dict[str, int](), 0
        for k, (d, need) in enumerate(zip(days, needs, strict=False)):
            w = _weather(d, need.travel)
            o = _dress(w, _one_coat(wearable, c), packed, need, (user_rules, gender, ago, until))
            if o is None:
                return None
            prefs = pk.Prefs(rules=tuple(user_rules), look=_look(need, gender, time.monotonic()))
            full = check.Day.of(w, pk._index(wearable), prefs)
            # Hard issues only — a coat left off on a mild morning is no fault — and the
            # cabin with the coat off on a travel day (Codex review, 2026-12-27).
            cabin = need.travel and _cold_on_board(o.picks, check.Day.of(_cabin_weather(w), pk._index(wearable),
                                                                         prefs), by_id)
            n, outs[k] = n + len(check.hard(check.issues(o.picks, full))) + cabin, o
            # Then how smart the interview looks: its coat is the trip's (smarten.shown_level).
            smart -= smarten.shown_level(o.picks, by_id) if need.level > KINDS["work"][0] else 0
            ago = {**{i: v + 1 for i, v in ago.items()}, **{v: 1 for v in o.picks.values() if v}}
        return (n, smart), outs
    done = [(r[0], i, c, r[1]) for i, c in enumerate(cands[:MAX_COATS]) if (r := trial(c)) is not None]
    if not done:
        return None, {}
    _, _, coat, outs = min(done, key=lambda r: (r[0], r[1]))
    return coat, outs


def _coat_of(o: "funnel.Outfit | None", by_id: dict) -> str | None:
    """The coat an outfit wears, if its outer layer is one (a cardigan is not)."""
    iid = o.picks.get("outer") if o is not None else None
    return iid if iid and check.is_coat(by_id.get(iid) or {}) else None


def _one_coat(items: list[dict], coat: str | None) -> list[dict]:
    """The wardrobe with every coat but the trip's taken out, once there is one."""
    return items if coat is None else [i for i in items if i["id"] == coat or not check.is_coat(i)]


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
