"""The suitcase made to agree with the planned mornings (user, 2026-12-28: "What's been
recommended in picture vs selected are different").

The packing model writes the list first, and the planner (tripplan.py) dresses each
morning afterwards, from the whole wardrobe. The two disagreed: the list said "Navy
button-up, interview appropriate base" while the interview's picture wore a polo, and
the list kept a polo, cargo trousers and boots that no morning wore. Once every day of
the trip has a planned morning, the pictures are the plan: a garment you can see that
no morning wears stays home, and the ones worn say which days they are for.

Underwear, socks and accessories are left as the list has them: underwear is counted
by the trip's length (packing.top_up), and a scarf or an umbrella is the model's call.
"""
from vocab import NON_SLOT_TYPES

SHOWN = frozenset({"base", "mid", "outer", "bottoms", "footwear"})   # what a morning's picture shows


def covers(plan: list[dict], needs: list, trip: tuple) -> bool:
    """Every day of the trip planned from a forecast, for everything it is packed for: then
    nothing outside the pictures needs a visible garment. `needs`: the planned mornings'
    (tripplan.Need); `trip`: (the weather's mode, its styles[, its length in days]).

    Past the forecast's reach the mornings are dressed for average days while the list packs
    for the years' extremes (packing.trip_range). And a trip asked for in two styles is
    packed for both, while a morning with no event to dress for wears only the first: there
    the list stays as packed (Codex review). A day the calendar names ("an interview and a
    dinner out") or a travel day is dressed for all it is for."""
    mode, styles, *length = trip
    n_days = length[0] if length else 0
    every = len(set(styles)) < 2 or all(n.why for n in needs[:len(plan)])
    return mode == "forecast" and every and 0 < n_days <= len(plan)


def _why(days: list[dict]) -> str:
    words = list(dict.fromkeys(w for d in days for w in (d.get("for") or ["the trip"])))
    return ("for " + " and ".join(words))[:60]


def _shown(p: dict, by_id: dict) -> bool:
    """A garment a picture would show. Socks file under footwear, but no morning wears
    them (NON_SLOT_TYPES), so they are never pictured and stay as packed (Codex review)."""
    return p["category"] in SHOWN and (by_id.get(p["id"]) or {}).get("type") not in NON_SLOT_TYPES


def _qty(mornings: int, item: dict) -> int:
    """A top is clean each morning it is worn as one: a copy a morning, as many as are owned
    (Codex review: four of one tee, worn every day, cut to one) — counted by how it is worn,
    since a shirt may be filed as a mid layer. Trousers, a sweater, shoes or a coat worn
    twice are still one."""
    return min(mornings, int(item.get("availableCount") or 1)) if mornings else 1


def match(plan: list[dict], pack: list[dict], text: str | None, by_id: dict) -> str | None:
    """Repair `pack` in place to the plan's garments; returns the packing text rewritten to
    say so, since its bullets were written for the list before (tripplan.mornings adds
    its coat line after). `by_id`: the closet's items by id."""
    worn: dict[str, list[dict]] = {}
    for day in plan:
        for iid in dict.fromkeys(v for v in (day.get("picks") or {}).values() if v):
            worn.setdefault(iid, []).append(day)
    as_top = {iid: sum((d.get("picks") or {}).get("base") == iid for d in days) for iid, days in worn.items()}
    left = [p for p in pack if _shown(p, by_id) and p["id"] not in worn]
    pack[:] = [{**p, "qty": _qty(as_top[p["id"]], by_id.get(p["id"]) or {}), "why": _why(worn[p["id"]])}
               if _shown(p, by_id) else p for p in pack if p not in left]
    if not text:
        return text
    # The model's bullets, the top-up line and its tip name the garments the list had before
    # this, and now contradict it (live probe: "Tops: One navy long-sleeve button-up shirt"
    # above a list without it; a tip to "layer the navy shirt"). The pictures say the rest.
    lines = [f"• Packed to match the {len(plan)} mornings pictured."]
    if left:
        lines.append("• Left at home, worn on none of them: "
                     + ", ".join(str(p.get("label") or "an item") for p in left) + ".")
    # A top pictured on more mornings than there are copies: the wardrobe's shortfall check
    # counts what is owned, not what the plan repeats, so it is said here (Codex review).
    lines += [f"• {p['label']} is pictured on {as_top[p['id']]} mornings and you have {p['qty']}: "
              "wear it again or wash it." for p in pack if p["id"] in as_top and as_top[p["id"]] > p["qty"]]
    return "\n".join(lines)
