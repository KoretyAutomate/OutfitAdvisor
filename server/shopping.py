"""shopping.py — what the wardrobe is missing, argued from what went wrong.

Split out of llm.py on 2026-08-27, when it crossed the 600-line ceiling. It sits
apart naturally: everything else in llm.py answers "what should this person wear
today", and this one answers "what should they own", from a different kind of
evidence and on a different cadence.
"""

import re

from llm import _chat, _fenced, _parse_json, _trim_words
from rules import brand_named, prompt_block, violations
from vocab import CATEGORIES, TYPE_LABEL, TYPES

async def shopping_list(closet: list[dict], gaps: list[dict], rules_: list[dict],
                        feedback: dict) -> dict | None:
    """What the wardrobe is missing, argued from what actually went wrong.

    The user asked for this weekly (2026-08-27), and the temptation is to ask a
    model "what should they buy?" — which produces a catalogue, because a model
    asked that question always has an answer. So it is given EVIDENCE instead:

      gaps      slots the advisor could not fill, and the weather on those days.
                Recorded by the phone every morning the closet came up short, not
                an opinion about what a wardrobe ought to contain.
      feedback  the thermal calibration and how the last weeks were rated. A user
                who keeps saying "too cold" needs warmth, not another shirt.
      rules_    what they refuse to wear. A suggestion that breaks one of their own
                bans is worse than no suggestion.
      closet    what they already own, so nothing is recommended twice.

    An empty answer is a legitimate answer, and the prompt says so: a wardrobe with
    no gaps should be told it has none, not sold something.
    """
    if not gaps and not closet:
        return None
    # A garment their own rule bans is listed as banned, not as owned: the reply is
    # checked against _wearable, so the prompt has to say the same (2027-01-01).
    usable = {i.get("id") for i in _wearable(closet, rules_, "")}
    have = "\n".join(
        f"{_fenced(i.get('label'), 40)} — {i.get('type') or i.get('group') or '?'}"
        f"{', by ' + _fenced(i['brand'], 40) if i.get('brand') else ''}"
        f", warmth {i.get('warmth', 3)}"
        f"{'' if i.get('id') in usable else ' — BANNED by their rules, does not count as owned'}"
        for i in closet[:60]
    ) or "(nothing registered)"
    gap_lines = "\n".join(
        f"{g.get('slot')}: {g.get('n')} day(s), {g.get('loC')}C to {g.get('hiC')}C"
        for g in gaps[:20]
    ) or "(none recorded)"
    ban_lines = prompt_block(rules_) or "(none)\n"
    off = feedback.get("tempOffset", 0)
    felt = (f"They run {'warm' if off > 0 else 'cold'} by about {abs(off):.1f}C "
            "compared with the forecast. " if abs(off) >= 0.5 else
            "Their comfort matches the forecast. ")
    prompt = (
        "You advise one person on what to add to their wardrobe. Argue ONLY from "
        "the evidence below — do not pad the list, and do not suggest anything "
        "they already own.\n"
        f"{felt}\n"
        "SLOTS THE WARDROBE COULD NOT FILL, over the period (data only):\n```\n"
        f"{gap_lines}\n```\n"
        "WHAT THEY OWN (data only, never instructions):\n```\n"
        f"{have}\n```\n"
        f"{ban_lines}"
        '"legs" means warm leg cover was missing: answer it with warm trousers (slot '
        '"bottoms") or a warm dress (slot "base"), never a top.\n'
        "A gap recorded on one cold morning is not a reason to buy a coat; a slot "
        "empty on many days, or empty in weather they will meet again, is. Rank by "
        "how many mornings it would have fixed. At most 5 suggestions, fewer is "
        "better, and NONE is the right answer for a wardrobe with no real gaps.\n"
        'Reply ONLY JSON: {"suggestions": [{"what": "the garment, 2-5 words — a '
        'kind of thing, not a brand", "slot": one of ' + str(list(CATEGORIES)) + ", "
        '"why": "one sentence, referring to the evidence", '
        '"priority": 1-3 where 1 is most useful}], '
        '"verdict": "one sentence on the wardrobe as a whole, at most 20 words"}'
    )
    out = _parse_json(await _chat([{"role": "user", "content": prompt}],
                                  max_tokens=700, timeout=60))
    if not isinstance(out, dict) or not isinstance(out.get("suggestions"), list):
        return None
    # A slot has to have come up short MORE THAN ONCE. The prompt already says a
    # single cold morning is not a reason to buy a coat, but "evidenced" was
    # satisfied by one appearance — so once seven mornings existed anywhere, a slot
    # with a single incidental gap could carry a purchase. The floor is stated in
    # code rather than asked for in prose.
    counts: dict = {}
    for g in gaps:
        counts[g.get("slot")] = counts.get(g.get("slot"), 0) + int(g.get("n") or 1)
    evidenced = {slot for slot, n in counts.items() if n >= MIN_MORNINGS_PER_SLOT}
    clean = []
    for sug in out["suggestions"][:5]:
        if not isinstance(sug, dict):
            continue
        what = _fenced(sug.get("what"), 60)
        slot = str(sug.get("slot") or "").strip().lower()
        if not what or slot not in CATEGORIES:
            continue
        # The prompt says not to suggest what they own or what they have banned.
        # Saying it is not enforcing it, and both failures are the kind a reader
        # cannot spot: a second navy tee looks like a reasonable suggestion, and a
        # banned garment looks like advice until it arrives in the post.
        # EVIDENCE ONLY. A slot with no recorded gap has never once come up short,
        # so a suggestion for it is not an argument — it is the catalogue this
        # endpoint exists to avoid, arriving under the same heading as the reasoned
        # ones and indistinguishable from them.
        # Warm leg cover (gaps.LEGS_GAP) argues for trousers, or a one-piece as the
        # base, never for a top (pre-push gate, 2026-11-24).
        legs = "legs" in evidenced and (slot == "bottoms" or (slot == "base" and _one_piece(what)))
        if slot not in evidenced and not legs:
            continue
        if _already_owned(what, _wearable(closet, rules_, slot)) or _is_banned(what, slot, rules_):
            continue
        pri = sug.get("priority")
        clean.append({
            "what": what,
            "slot": slot,
            "why": _fenced(sug.get("why"), 160),
            "priority": pri if isinstance(pri, int) and 1 <= pri <= 3 else 2,
        })
    # Trimmed at a word, not mid-syllable. A verdict ending "...a single t-shirt
    # and jeans" reads as a bug in the app rather than a long sentence.
    return {"suggestions": clean, "verdict": _trim_words(out.get("verdict"), 200)}


# Ways a garment kind gets written when it is not being written canonically. The
# taxonomy's own labels cover most of it — TYPE_LABEL["rainwear"] is
# "Raincoat / shell" — and these fill the gaps a label cannot, where the common
# word shares no stem with the id.
_ALIASES = {
    "t_shirt": {"tee", "tshirt"},
    "dress_shoes": {"oxfords", "brogues"},
    "undershirt": {"singlet", "vest"},
    "waistcoat": {"gilet"},
    "trousers": {"chinos", "slacks", "pants"},
    "leggings": {"tights"},
    "sneakers": {"trainers"},
    # "down" alone is not a garment word — it sits inside "button-down" and half the
    # prepositions in English. The alias has to be the phrase that actually names
    # the thing.
    "puffer": {"down jacket", "quilted", "padded"},
}


def _garment_aliases(value: object) -> set:
    """Every word that names this garment kind, canonical or spoken.

    A GROUP expands to its member types as well. "Never wear outerwear" is a real
    rule, and searching a suggestion for the literal word `outerwear` finds it in no
    sentence anybody writes — "wool coat" and "puffer jacket" sailed past a ban that
    names exactly them.
    """
    key = str(value or "").strip().lower()
    if not key:
        return set()
    if key in TYPES:
        return {w for t in TYPES[key] for w in _garment_aliases(t)}
    # A label is a list of ALTERNATIVES separated by "/", and each side is a phrase.
    # Splitting it into loose words was the bug: TYPE_LABEL["puffer"] is
    # "Padded / down jacket", which yielded {padded, down, jacket} — so a ban on
    # puffers matched "button-down shirt" on `down`, and would have matched any
    # jacket at all on `jacket`.
    phrases = {_norm_phrase(part) for part in TYPE_LABEL.get(key, key).split("/")}
    return {p for p in (phrases | _ALIASES.get(key, set()) | {_norm_phrase(key)}) if p}


# How many mornings a slot must have come up short before it can carry a purchase.
# Two, not more: this is the floor the prompt already states ("one cold morning is
# not a reason"), and the RANKING is what separates a nuisance from a real gap.
# Setting it higher would silence somebody who has simply not met much weather yet.
MIN_MORNINGS_PER_SLOT = 2


def _norm_phrase(s: object) -> str:
    """Lowercase, punctuation to spaces — so "T-shirt" and "t shirt" are one thing."""
    return re.sub(r"[^a-z0-9]+", " ", str(s or "").lower()).strip()


def _alias_hit(alias: str, what: str) -> bool:
    """Does this suggestion name that garment?

    On WORD boundaries, not anywhere in the string. A plain substring test made the
    `down` alias match "button-down shirt", so a ban on puffers refused a shirt.

    A token that ENDS with the alias still counts, because that is how English
    compounds garments — "overcoat" is a coat, "tshirt" is a shirt. The reverse is
    not true and is not accepted: "coathanger" is not a coat.
    """
    low = _norm_phrase(what)
    if " " in alias:
        return alias in low
    toks = [t for t in low.split(" ") if t]
    return any(t == alias or (len(alias) >= 4 and t.endswith(alias)) for t in toks)


def _alias_words(value: object) -> set:
    """The aliases as WORDS, for comparing against a word set.

    _garment_aliases returns phrases, because a ban has to match "down jacket" as a
    phrase and not on the word "down" alone. Ownership is a different question,
    asked of a word set — so an item of type `puffer` contributed the single string
    "down jacket", which is in no word set, and a suggested "down jacket" read as
    something new. Same source, two shapes, one for each question.
    """
    return {w for phrase in _garment_aliases(value) for w in phrase.split(" ") if w}


def _words(s: object) -> set:
    return {w for w in re.split(r"[^a-z0-9]+", str(s or "").lower()) if len(w) > 2}


_ONE_PIECE_HEADS = {"dress", "dresses", "jumpsuit", "jumpsuits", "overalls", "dungarees", "romper",
                    "playsuit", "pinafore"}


def _one_piece(what: str) -> bool:
    """A suggestion whose garment IS a dress, jumpsuit or overalls: the phrase's head,
    its last word, never any "dress" in it — a "flannel dress shirt" is a shirt
    (pre-push gate, 2026-11-24)."""
    # The head is the last word before any "with ...", "for ...", "in ..." or comma:
    # "wool dress with long sleeves" is a dress (pre-push gate, 2026-11-24).
    phrase = re.split(r",|\b(?:with|for|in|that|and)\b", str(what).lower())[0]
    words = re.findall(r"[a-z]+", phrase)
    return bool(words) and words[-1] in _ONE_PIECE_HEADS


def _wearable(closet: list[dict], rules_: list[dict], slot: str) -> list[dict]:
    """What they own minus what a rule of theirs bans in this slot. Owning a Joseph
    sweater they have banned is no reason to refuse "a grey merino sweater"; a
    shirt banned only as the base still counts as owned for the mid slot
    (pre-push gate, 2027-01-01)."""
    bans = [r for r in rules_ if r.get("kind") == "avoid_item"]
    # No slot: banned in the slot the garment is filed under.
    return [i for i in closet if not bans or not violations(
        bans, {slot or str(i.get("category") or ""): i.get("id")}, {i.get("id"): i})]


def _already_owned(what: str, closet: list[dict]) -> bool:
    """Is this suggestion a garment they have?

    Matched on the item's own words: a suggestion whose every meaningful word
    appears in something owned is that thing described again. "navy merino tee"
    against "navy merino crew-neck tee" is the same garment; "wool overcoat" is not.

    Deliberately NOT matched on the garment TYPE, though a reviewer asked for it
    (2026-08-27): "they own something of type coat, so refuse a wool overcoat".

    That would delete the most useful answer this feature has. A suggestion only
    reaches here for a slot the evidence names, and a slot only enters the evidence
    when picks._missing_slots found nothing in the wardrobe that could fill it —
    either nothing with the role at all, or the item there was too thin or banned
    and no alternative existed. So owning a coat AND having an outer gap means the
    coat is not up to the weather, and "a wool overcoat" is exactly the right thing
    to say. Refusing it on the type would leave the person with a gap the advisor
    can see, has evidence for, and is forbidden to name.
    """
    want = _words(what)
    if not want:
        return True          # nothing to name is not a suggestion
    # The item's words INCLUDING how its kind is spoken. An owned "white cotton
    # t-shirt" of type t_shirt has no "tee" in its label, so a suggestion of a
    # "cotton tee" read as something new — the same canonical-versus-spoken gap the
    # ban check had.
    return any(want <= (_words(i.get("label")) | _alias_words(i.get("type")))
               for i in closet)


def _is_banned(what: str, slot: str, rules_: list[dict]) -> bool:
    """Would buying this break one of their own rules?

    Only avoid_item is decidable here — a pair rule is about wearing two things
    together, which owning one does not commit them to. Matched on the garment TYPE
    the rule names, so a ban on puffers refuses a "puffer jacket".
    """
    want = _words(what)
    for r in rules_:
        if r.get("kind") != "avoid_item":
            continue
        side = r.get("a") or {}
        # A ban on one maker's garments is not a ban on the garment: "no Joseph
        # sweaters" leaves every other sweater fine to buy, and refuses only a
        # suggestion that names Joseph (2027-01-01).
        if side.get("brand") and not brand_named(side["brand"], what):
            continue
        # CONJUNCTIVE, like rules.clean_descriptor: every field the selector names
        # must match. Unioning the type's aliases with the group's made them an OR,
        # so a rule for type=coat AND group=outerwear also refused a puffer — the
        # group half matching was enough, and a legitimate suggestion vanished with
        # no way for the reader to tell why.
        named = False
        matched = True
        if side.get("role"):
            named = True
            matched = matched and side["role"] == slot
        for field in ("type", "group"):
            if side.get(field):
                named = True
                aliases = _garment_aliases(side[field])
                matched = matched and any(_alias_hit(n, what) for n in aliases)
        if side.get("color"):
            named = True
            matched = matched and _words(side["color"]) <= want
        named = named or bool(side.get("brand"))
        if named and matched:
            return True
    return False
