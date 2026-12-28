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


def covers(plan: list[dict], n_days: int, mode: str) -> bool:
    """Every day of the trip planned from a forecast: then nothing outside the pictures needs a
    visible garment. Past the forecast's reach the mornings are dressed for average days while
    the list packs for the years' extremes (packing.trip_range), so it stays (Codex review)."""
    return mode == "forecast" and 0 < n_days <= len(plan)


def _why(days: list[dict]) -> str:
    words = list(dict.fromkeys(w for d in days for w in (d.get("for") or ["the trip"])))
    return ("for " + " and ".join(words))[:60]


def _shown(p: dict, by_id: dict) -> bool:
    """A garment a picture would show. Socks file under footwear, but no morning wears
    them (NON_SLOT_TYPES), so they are never pictured and stay as packed (Codex review)."""
    return p["category"] in SHOWN and (by_id.get(p["id"]) or {}).get("type") not in NON_SLOT_TYPES


def _qty(p: dict, mornings: int, by_id: dict) -> int:
    """A top is clean each morning it is worn: one copy a morning, as many as are owned
    (Codex review: four of one tee, worn every day, cut to one). Trousers, a sweater,
    shoes or a coat worn twice are still one."""
    if p["category"] != "base":
        return 1
    return max(1, min(mornings, int((by_id.get(p["id"]) or {}).get("availableCount") or 1)))


def match(plan: list[dict], pack: list[dict], text: str | None, by_id: dict) -> str | None:
    """Repair `pack` in place to the plan's garments; returns the packing text rewritten to
    say so, since its bullets were written for the list before (tripplan.mornings adds
    its coat line after). `by_id`: the closet's items by id."""
    worn: dict[str, list[dict]] = {}
    for day in plan:
        for iid in dict.fromkeys(v for v in (day.get("picks") or {}).values() if v):
            worn.setdefault(iid, []).append(day)
    left = [p for p in pack if _shown(p, by_id) and p["id"] not in worn]
    pack[:] = [{**p, "qty": _qty(p, len(worn[p["id"]]), by_id), "why": _why(worn[p["id"]])}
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
    return "\n".join(lines)
