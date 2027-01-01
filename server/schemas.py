"""schemas.py — the request bodies, and the sanitizer they all share.

Split out of app.py (2026-08-24): the shapes the phone sends, validators side by
side, because they share one rule — free text destined for an LLM prompt is
length-capped and character-stripped HERE, once, so no endpoint has to remember.

Injection posture lives here too — see the note on _TEXT_OK.
"""

import datetime as dt
import re
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

import garment
import metno
import season
import taste
import vocab

# Free text destined for the LLM prompt: keep word chars (incl. CJK), spaces,
# and a few naming chars. Kills backticks, braces, newlines — the fence-escape
# and JSON-confusion vectors.
_TEXT_OK = re.compile(r"[^\w \-'&/()+.,]", flags=re.UNICODE)
# The same shape ClosetItem.id is validated against. An id that could not have been
# a closet id could not name a garment we sent, so it is dropped before it can reach
# a prompt or a lookup.
_ID_OK = re.compile(r"[A-Za-z0-9\-]{8,64}")


# What a vision model writes when it cannot read a label. Each would otherwise be
# filed as the maker's name.
_NO_BRAND = {"", "unknown", "none", "null", "n/a", "na", "unbranded", "generic",
             "no brand", "not visible", "unclear", "unreadable"}


def _clean(s: str, max_len: int) -> str:
    return _TEXT_OK.sub("", s)[:max_len].strip()


# The eleven slots, plus `accessories` from phones before v1.62 (vocab.LEGACY_CATEGORY).
Slot = Literal["inner", "base", "mid", "outer", "bottoms", "footwear",
               "belt", "neck", "head", "hands", "umbrella", "accessories"]


class ClosetItem(BaseModel):
    id: str = Field(..., min_length=8, max_length=64, pattern=r"^[A-Za-z0-9\-]+$")
    label: str = Field(..., min_length=1, max_length=60)
    # `category` is the item's PRIMARY layer — still the tie-breaker when the model
    # duplicates a pick — but it no longer decides what the item may be worn as.
    category: Slot
    # What the garment IS, for grouping the wardrobe into folders (2026-08-10).
    # Optional: closets saved before this field exist, and are mapped from category.
    #
    # `knitwear` is STILL ACCEPTED here although it stopped being a group on
    # 2026-08-20. A phone running an older build sends it, and a Literal rejection
    # is a 422 on the whole /advice request — every other item in the closet lost
    # because one of them used last week's spelling. vocab.canonical_group() maps
    # it to `tops` inside _derive.
    group: Literal["underwear", "tops", "knitwear", "outerwear", "bottoms",
                   "onepiece", "footwear", "accessories"] | None = None
    # Second level of the taxonomy (2026-08-14, extended 2026-08-20): WHICH KIND of
    # garment inside that group — "Tops > Polo". Deliberately a plain string
    # validated against the group's own list rather than a Literal: a type that does
    # not belong to the group is DROPPED (see vocab.normalize_type), never a 422, so
    # a closet saved before this field and a /classify guess that misses both stay
    # usable.
    #
    # No `max_length` here, deliberately. A Field constraint runs BEFORE the model
    # validator that normalizes this, so an over-long unknown type would 422 the
    # whole request — exactly the rejection the paragraph above promises never
    # happens. The bound is applied in `_cap_type` below instead, which is a
    # `before` validator and so cannot invert the order. The longest real type is
    # `dress_shoes` (11), so capping at 24 can never truncate a valid value into an
    # invalid one.
    type: str | None = None
    # Every layer this ONE garment can play across the year — a shirt is the outer
    # layer at 30C and a base under a coat at 8C. Empty/absent => [category], i.e.
    # exactly the old fixed behaviour, so an old closet is unchanged.
    roles: list[Slot] = Field(default_factory=list, max_length=12)
    colors: list[str] = Field(default_factory=list, max_length=3)
    warmth: int = Field(3, ge=1, le=5)
    # WHICH SCALE that number was written on (2026-08-31). "absolute" is the old
    # "1=summer-thin, 5=deep-winter"; "home" is a wearer's own year, and then
    # `warmthAnchors` says WHOSE. Absent means absolute, which is the only safe
    # reading of a closet saved before this field — re-reading an old number on the
    # new scale demotes it by about a level, and would reject garments the wearer
    # has worn happily for months without anybody touching them. A garment migrates
    # when it is re-graded, not when the app updates.
    warmthScale: Literal["absolute", "home"] = "absolute"
    # [cold, avg, hot] — the anchors this garment's number was graded against.
    # Carried per GARMENT rather than per request, because "home" alone says a
    # number was graded against somebody's year without saying whose: a jumper
    # graded in Singapore would be re-read against Oslo's anchors after a move, by a
    # climate that never saw it. Ignored unless warmthScale is "home", and anything
    # unusable falls back to the absolute table like every other refusal here.
    # Both raised by the pre-push reviewer, 2026-08-31.
    warmthAnchors: list[float] | None = None

    @field_validator("warmthAnchors", mode="before")
    @classmethod
    def _sane_anchors(cls, v):
        """Anything unusable is DROPPED, never raised on — and `before`, so no Field
        constraint can 422 ahead of it. A garment carrying nonsense must cost its own
        calibration and nothing else: 422-ing here would lose the wearer their whole
        morning because one item in a hundred had a bad triple. Same posture as
        `type` above, for the same reason."""
        if not isinstance(v, list) or len(v) != 3:
            return None
        try:
            a = [float(x) for x in v]
        except (TypeError, ValueError):
            return None
        return a if all(-90.0 <= x <= 60.0 for x in a) else None
    formality: list[Literal["casual", "smart", "active"]] = Field(default_factory=list)
    waterproof: bool = False
    availableCount: int = Field(1, ge=1, le=99)
    # The maker, as READ off the garment — a logo or a label legible in the photo —
    # or typed by the wearer (user, 2026-09-30). None means nobody knows, and that is
    # the common answer: a 512 px picture of a folded tee rarely shows a tag. No
    # Field max_length, for the same reason `type` has none: a constraint runs ahead
    # of the `before` validator and would 422 the whole closet over one long name.
    brand: str | None = None
    # How far the sleeves reach (user, 2026-09-30) — for the rule that a long sleeve
    # never goes under a short one (layers.py). None means not stated; layers then
    # reads it off the name or the kind, and an answer it still cannot find never
    # triggers the rule.
    sleeve: Literal["short", "long", "none"] | None = None
    # Solid or busy (user, 2026-10-07: style check). None = not stated; style.py
    # then reads the name, and an unknown pattern never triggers the rule.
    pattern: Literal["solid", "striped", "checked", "print", "graphic"] | None = None
    # Main fabric (user, 2026-10-09: laundry split by material, e.g. delicates).
    # Only the phone's laundry loads read it; None = not stated.
    fabric: str | None = None
    # What the funnel reads per garment (user, 2026-10-20; garment.py): the dress level
    # 1-5, a shoe's upper and a knit's gauge. None = not stated; garment.py then reads
    # the name and the kind. Anything else is DROPPED, never a 422 — same as `pattern`.
    level: int | None = None
    material: str | None = None
    gauge: str | None = None
    # The seasonal closet (user, 2026-11-18; season.py): "auto" judges by warmth,
    # "all" is never out of season, "warm"/"cold" are warm or cold months only.
    # Unknown values read as "auto", never a 422.
    season: str = "auto"

    @field_validator("season", mode="before")
    @classmethod
    def _season(cls, v):
        return v if v in season.MODES else "auto"

    @field_validator("level", mode="before")
    @classmethod
    def _known_level(cls, v):
        return v if isinstance(v, int) and not isinstance(v, bool) and v in garment.LEVELS else None

    @field_validator("material", mode="before")
    @classmethod
    def _known_material(cls, v):
        v = v.strip().lower() if isinstance(v, str) else v
        return v if v in garment.MATERIALS else None

    @field_validator("gauge", mode="before")
    @classmethod
    def _known_gauge(cls, v):
        v = v.strip().lower() if isinstance(v, str) else v
        return v if v in garment.GAUGES else None

    @field_validator("fabric", mode="before")
    @classmethod
    def _known_fabric(cls, v):
        """Anything else is DROPPED, not a 422 — same posture as `pattern`."""
        v = v.strip().lower() if isinstance(v, str) else v
        return v if v in vocab.FABRICS else None

    @field_validator("pattern", mode="before")
    @classmethod
    def _known_pattern(cls, v):
        """Anything else is DROPPED, not a 422 — same posture as `sleeve`."""
        v = v.strip().lower() if isinstance(v, str) else v
        return v if v in ("solid", "striped", "checked", "print", "graphic") else None

    @field_validator("sleeve", mode="before")
    @classmethod
    def _known_sleeve(cls, v):
        """Anything else is DROPPED, not a 422 — same posture as `type`."""
        v = v.strip().lower() if isinstance(v, str) else v
        return {"sleeveless": "none"}.get(v, v) if v in ("short", "long", "none", "sleeveless") else None

    @field_validator("brand", mode="before")
    @classmethod
    def _san_brand(cls, v):
        """Sanitized, capped, and the model's ways of saying "can't tell" collapsed
        to None — never raised on. "unknown" stored as a brand would be shown on the
        tile as if somebody had read it off the label."""
        if not isinstance(v, str):
            return None
        v = _clean(v, 40)
        return None if v.lower() in _NO_BRAND else (v or None)

    @model_validator(mode="after")
    def _derive(self):
        # Normalize here, once, so every consumer (advice, packing, prompts) reads
        # the same already-safe values and none of them has to remember the rules.
        #
        # reconcile() replaced a normalize_roles() + group-default pair that treated
        # the fields as independent, which is how a `tops` item could arrive carrying
        # the `inner` role and reach closet.py as a legal undershirt (user,
        # 2026-08-18). A contradictory item cannot be constructed now.
        cat, grp, kind, roles = vocab.reconcile(
            self.category, self.group, self.roles, self.type
        )
        object.__setattr__(self, "category", cat)
        object.__setattr__(self, "group", grp)
        object.__setattr__(self, "type", kind)
        object.__setattr__(self, "roles", roles)
        # A stated level decides the tags too, whatever an older phone sent beside it.
        if self.level is not None:
            object.__setattr__(self, "formality", list(garment.LEVEL_FORMALITY[self.level]))
        return self

    @field_validator("type", mode="before")
    @classmethod
    def _cap_type(cls, v):
        """Bound the field without ever rejecting it.

        `before` is load-bearing: it runs ahead of the `after` model validator that
        calls reconcile(), so an over-long value is cut down rather than raised on.
        Anything still unrecognised is dropped there, as the field's own docstring
        promises.
        """
        return v[:24] if isinstance(v, str) else v

    @field_validator("label")
    @classmethod
    def _san_label(cls, v: str) -> str:
        v = _clean(v, 60)
        if not v:
            raise ValueError("label empty after sanitization")
        return v

    @field_validator("colors")
    @classmethod
    def _san_colors(cls, v: list[str]) -> list[str]:
        return [c for c in (_clean(x, 20) for x in v) if c]


class Prefer(BaseModel):
    """One garment the wearer keeps choosing for a slot, and how often."""

    slot: Slot
    # The id as well as the label: two garments can share a name, and a preference
    # that names only the label cannot say which was reached for — so the advisor
    # could honour it faithfully with the wrong item.
    id: str = Field("", max_length=64, pattern=r"^[A-Za-z0-9\-]*$")
    label: str = Field("", max_length=60)
    n: int = Field(1, ge=1, le=400)

    @field_validator("label")
    @classmethod
    def _san_label(cls, v: str) -> str:
        return _clean(v, 60)


class ClimateAnchors(BaseModel):
    """The home climate the 1-5 warmth scale is measured against (2026-08-30).

    Three numbers, not a location: the phone computes them ONCE from POST /climate
    and caches them, so the server keeps learning nothing about where the wearer
    lives from one morning to the next. Bounded floats, so they add no
    prompt-injection surface — the same reasoning that shaped tempOffset.

    Ordering is NOT validated here. A degenerate scale must cost the wearer their
    warmth calibration, never their morning advice, so picks.Climate.of() reads
    these and returns None for anything it cannot use — falling back to the
    absolute table, which is what every wearer had before today.
    """

    cold: float = Field(..., ge=-90, le=60)   # coldest month's midpoint -> warmth 5
    avg: float = Field(..., ge=-90, le=60)    # annual average           -> warmth 3
    hot: float = Field(..., ge=-90, le=60)    # warmest month's midpoint -> warmth 1


class ClimateRequest(BaseModel):
    """Where to measure the climate from. The phone sends its COARSE home area
    (rounded to 1dp, ~11km) — never live GPS, which is never persisted at all."""

    lat: float = Field(..., ge=-90, le=90)
    lon: float = Field(..., ge=-180, le=180)


class StyleVotes(BaseModel):
    """What the wearer said about how outfits LOOKED (user, 2026-10-07).

    Summarised on the phone from thumbs up/down on the outfit card into garment
    PAIRS:
      disliked  voted down on two different days and never up — enforced
      hint      voted down once — a hint to the model only
      liked     voted up at least twice — a hint
      notes     "what's off?" sentences that could not become a rule
    Every bound is applied by DROPPING, never by a 422: a malformed vote must cost
    the vote, not the morning.
    """

    liked: list[list[str]] = Field(default_factory=list)
    disliked: list[list[str]] = Field(default_factory=list)
    hint: list[list[str]] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)

    @field_validator("liked", "disliked", "hint", mode="before")
    @classmethod
    def _pairs(cls, v: object) -> list:
        if not isinstance(v, list):
            return []
        out = [[p[0], p[1]] for p in v if isinstance(p, list) and len(p) == 2
               and all(isinstance(x, str) and _ID_OK.fullmatch(x) for x in p)
               and p[0] != p[1]]
        return out[:30]

    @field_validator("notes", mode="before")
    @classmethod
    def _notes(cls, v: object) -> list:
        if not isinstance(v, list):
            return []
        return [n for n in (_clean(x, 120) for x in v if isinstance(x, str)) if n][:5]


class AdviceRequest(BaseModel):
    lat: float = Field(..., ge=-90, le=90)
    lon: float = Field(..., ge=-180, le=180)
    # Closed vocabularies — free strings would flow into the LLM prompt (injection)
    # and the engine; anything else is a 422 before it touches either.
    gender: Literal["man", "woman", "neutral"] = "neutral"
    style: Literal["casual", "smart", "active"] = "casual"
    day: int = Field(0, ge=0, le=1)  # 0 = today (morning push), 1 = tomorrow
    # What kind of day it is, from the phone's office days or today's override
    # (user, 2026-10-12: "differentiate WFH days and in office days"). A closed
    # vocabulary; absent = the phone has no schedule, and the prompt says nothing.
    occasion: Literal["office", "wfh", "off"] | None = None
    # Personal thermal calibration from the phone's 5-point feedback (2026-07-27).
    # ADDED to the temps the recommender sees: positive = user ran warm = dress
    # lighter. A bounded float, so it adds no prompt-injection surface. The phone
    # owns the rating history; the server stays stateless and just applies it.
    tempOffset: float = Field(0.0, ge=-6, le=6)
    # The hour a calendar event keeps the wearer out until, read on the phone (user,
    # 2026-10-10): the day is dressed for 08:00-19:00 unless an evening event runs later. An
    # hour, nothing else — the event's title and place stay on the phone. Out of range is
    # dropped, never a 422: the morning push must not fail over a calendar.
    outUntil: int | None = None
    tz: metno.Zone = None  # the phone's IANA zone, for the backup forecast (2026-12-01)
    # What they wore lately, {item id: days ago}, from the phone's wear log
    # (2026-10-11): the advisor avoids repeating yesterday when something else suits.
    recent: dict[str, int] = Field(default_factory=dict, max_length=80)
    # Phone-side closet: AVAILABLE items only (rotation already applied on the
    # phone — items in the laundry are never sent). Absent/empty = generic advice.
    closet: list[ClosetItem] | None = Field(None, max_length=100)
    # The wearer's own prohibitions, parsed once by /rule and held on the phone
    # (2026-08-24). Passed through to rules.clean_rules(), which drops anything it
    # cannot enforce rather than 422-ing the whole request — a stale rule from an
    # older build must never cost the user their morning advice.
    rules: list[dict] | None = Field(None, max_length=24)
    # "My closet is complete" (2026-08-27). The default stays False and keeps the
    # 2026-07-15 behaviour — a slot the wardrobe cannot fill gets a generic
    # suggestion, which answered a real complaint that a bare "None" told a user
    # with three registered shirts nothing about their legs. Once the user says the
    # wardrobe IS everything they own, that suggestion becomes an item they cannot
    # wear, so the slot is reported empty instead.
    closetOnly: bool = False
    # What the wearer actually reached for after reading a suggestion and deciding
    # otherwise (2026-08-29). A PREFERENCE, and deliberately not a rule: the user
    # has `rules` for what must never happen, and promoting "wore something else
    # twice" into a prohibition would take a decision they did not make.
    prefers: list[Prefer] = Field(default_factory=list, max_length=8)
    # What is ALREADY on the wearer's screen, when they ask again for the same day
    # (2026-09-03). {slot: item id} — the shape `picks` comes back in, so the phone
    # echoes what it was handed rather than deriving a second thing from it.
    #
    # This server remembers nothing between requests, which is a privacy property
    # and not an oversight, so it cannot know it has answered today already. Without
    # being told, a re-tap is a byte-identical request; the model answers a peaked
    # distribution the same way, and the wearer gets the same top and the same
    # trousers however many times they ask. The phone is the only party that knows.
    #
    # Filtered rather than rejected, like `rules`: an unknown slot or a malformed id
    # from an older build costs the re-roll, never the morning.
    shown: dict[str, str] = Field(default_factory=dict)
    styleVotes: StyleVotes | None = None
    # Why the wearer did NOT put on recent suggestions, in their own words (user,
    # 2026-10-16, rebuilt from August's keepscan). The thermal offset cannot carry
    # it: an outfit never worn has no felt temperature, and "too formal for my day"
    # is not one. Newest last; the phone owns the history and sends the last few.
    # Free text bound for a prompt, so it is cleaned like labels and fenced there;
    # over-long or malformed is DROPPED, never a 422 — the morning push must not fail.
    skipped: list[str] = Field(default_factory=list)
    # What they wore, day by day, with the occasion and the RAW weather (user,
    # 2026-11-14): the phone's oa.outfitlog. Shape-checked by taste.clean_worn, every
    # malformed entry DROPPED, never a 422; dated against the forecast later, in taste.
    worn: list[dict] = Field(default_factory=list)
    # The home climate's twelve monthly normal [low, high]s, January first (season.py).
    # Malformed is DROPPED (no season, actual weather only), never a 422.
    normals: list | None = None

    @field_validator("worn", mode="before")
    @classmethod
    def _worn(cls, v: object) -> list:
        return taste.clean_worn(v)

    @field_validator("normals", mode="before")
    @classmethod
    def _normals(cls, v: object) -> list | None:
        return season.clean_normals(v)

    @field_validator("recent", mode="before")
    @classmethod
    def _recent_days(cls, v):
        if not isinstance(v, dict):
            return {}
        return {str(k)[:80]: int(d) for k, d in list(v.items())[:80]
                if isinstance(d, int) and not isinstance(d, bool) and 0 <= d <= 14}

    @field_validator("skipped", mode="before")
    @classmethod
    def _skipped(cls, v: object) -> list:
        if not isinstance(v, list):
            return []
        # Bounded BEFORE cleaning, so an over-long list costs nothing to parse.
        return [r for r in (_clean(x, 80) for x in v[-20:] if isinstance(x, str)) if r][-5:]

    @field_validator("outUntil", mode="before")
    @classmethod
    def _evening_hour(cls, v):
        try:
            h = int(v)
        except (TypeError, ValueError):
            return None
        return h if 20 <= h <= 24 else None

    # `before`, so an explicit null from a build that sends the field unset reaches
    # this instead of pydantic's dict_type rejection. That would have been a 422 on
    # the whole request — the entire morning lost because the re-roll field was
    # spelled null rather than omitted, which is exactly what the note above
    # promises cannot happen.
    @field_validator("shown", mode="before")
    @classmethod
    def _clean_shown(cls, v: object) -> dict:
        if not isinstance(v, dict):
            return {}
        return {k: s for k, s in v.items()
                if k in vocab.CATEGORIES and isinstance(s, str)
                and _ID_OK.fullmatch(s)}


class KnownPlace(BaseModel):
    """One abbreviation the user has told their phone the meaning of."""

    abbr: str = Field("", max_length=40)
    city: str = Field("", max_length=80)

    @field_validator("abbr", "city")
    @classmethod
    def _san(cls, v: str) -> str:
        return _clean(v, 80)


class Gap(BaseModel):
    """One slot the wardrobe could not fill, and the weather it happened in.

    Counted on the PHONE, so this server stores nothing. "legs": warm leg cover (gaps.LEGS_GAP).
    """

    slot: Slot | Literal["legs"]
    n: int = Field(1, ge=1, le=400)
    loC: int = Field(0, ge=-60, le=60)
    hiC: int = Field(0, ge=-60, le=60)

    @field_validator("slot", mode="before")
    @classmethod
    def _cold_gap_is_outer(cls, v: object) -> object:
        """An app that predates the cold-morning gap files the server's "warmth" word
        as a slot of its own; for shopping it is evidence for `outer`."""
        return "outer" if v == "warmth" else v


class ShoppingRequest(BaseModel):
    """Ask what the wardrobe is missing, with the evidence for it.

    The closet is sent because a suggestion must not name something already owned;
    the gaps because they are what makes a suggestion an argument rather than a
    catalogue; the rules because a suggestion that breaks one of the user's own bans
    is worse than none.
    """

    closet: list[ClosetItem] | None = Field(None, max_length=100)
    gaps: list[Gap] = Field(default_factory=list, max_length=20)
    rules: list[dict] | None = Field(None, max_length=24)
    tempOffset: float = Field(0.0, ge=-6, le=6)

    @field_validator("gaps")   # an old accessories gap names no body area (2026-11-24)
    @classmethod
    def _no_legacy_gaps(cls, v: list) -> list:
        return [g for g in v if g.slot != vocab.LEGACY_CATEGORY]


# Moved here from app.py on 2026-08-31, at the 600-line ceiling (see the docstring).
class ClassifyRequest(BaseModel):
    # ~3MB of raw image, base64-encoded (~4M chars). The phone downscales to
    # ~512px first, so a real request is far smaller.
    imageB64: str = Field(..., min_length=100, max_length=4_200_000)
    # The wearer's warmth scale, so the classifier WRITES what the guard READS (2026-08-30):
    # a jumper photographed in Singapore and in Oslo were both given a 4.
    climate: ClimateAnchors | None = None


class TripOccasion(BaseModel):
    """What one trip day is for, classified ON THE PHONE from its calendar (2026-12-26)."""
    date: dt.date
    kind: Literal["interview", "formal", "work", "dinner"]


class PackingRequest(BaseModel):
    """Trip packing. Deliberately ABSENT: every event's title, notes, attendees and
    location string. The destination arrives as coordinates and a day's events as
    kinds (TripOccasion): the server never learns where, or what, by name."""

    lat: float = Field(..., ge=-90, le=90)
    lon: float = Field(..., ge=-180, le=180)
    start: dt.date
    end: dt.date
    type: Literal["business", "vacation"] = "vacation"
    gender: Literal["man", "woman", "neutral"] = "neutral"
    # A business trip is smart for meetings AND casual for evenings — one scalar
    # cannot express that, so packing takes a SET of registers (plan amendment T-3).
    styles: list[Literal["casual", "smart", "active"]] = Field(
        default_factory=lambda: ["casual"], min_length=1, max_length=3
    )
    closet: list[ClosetItem] | None = Field(None, max_length=100)
    # How far the destination is from home, in km — a DISTANCE, not a place. From ~300 km the trip starts
    # and ends in a cabin, and day 1 is dressed for that (2026-09-07). Optional: an older app gets no travel day.
    travelKm: float | None = Field(None, ge=0, le=25000)
    tz: metno.Zone = None  # the destination's zone, for the backup; no more than its coordinates say
    # The traveller's OWN calendar date. Once the trip is under way the phone is at
    # the destination, and "today" there can be tomorrow here: a Tokyo morning is
    # still yesterday evening on this server (the pre-push reviewer, 2026-09-10).
    # Optional; a date more than two days from the server's is ignored.
    today: dt.date | None = None
    # What the wearer has taught the advisor, now for packing too (2026-10-11): how
    # warm they run, and their rules. Bounded like /advice's; an invalid rule is
    # dropped by rules.clean_rules, never a 422.
    tempOffset: float = Field(0.0, ge=-6, le=6)
    rules: list[dict] | None = Field(None, max_length=24)
    occasions: list[TripOccasion] = Field(default_factory=list, max_length=124)

    @field_validator("end")
    @classmethod
    def _order(cls, v: dt.date, info) -> dt.date:
        start = info.data.get("start")
        if start and v < start:
            raise ValueError("end is before start")
        if start and (v - start).days > 30:
            raise ValueError("trip longer than 30 days")
        return v


class RuleRequest(BaseModel):
    """One line of feedback to be turned into a rule the server can check."""

    text: str = Field(..., min_length=2, max_length=200)
    # The makers in the wearer's closet, so a name the model has never heard of —
    # "D/him" — is read as the brand it is rather than dropped (2027-01-01).
    brands: list[str] = Field(default_factory=list, max_length=80)

    @field_validator("text")
    @classmethod
    def _san_text(cls, v: str) -> str:
        return _clean(v, 200)

    @field_validator("brands", mode="before")
    @classmethod
    def _san_brands(cls, v):
        """Filtered, never a 422: a bad entry is dropped, not the whole request."""
        out: list[str] = []
        for b in v if isinstance(v, list) else []:
            c = _clean(b, 40) if isinstance(b, str) else ""
            if c and c.lower() not in _NO_BRAND and c not in out:
                out.append(c)
        return out[:80]


class TriageRequest(BaseModel):
    """A calendar entry to judge. Free text, so it is sanitized exactly like closet
    labels before it reaches the prompt (plan amendment 1)."""
    title: str = Field("", max_length=120)
    location: str = Field("", max_length=120)
    nights: int = Field(1, ge=0, le=60)
    start: str = Field("", max_length=10)
    end: str = Field("", max_length=10)
    # The phone's own table of what its owner's abbreviations mean (2026-08-24).
    # A work calendar writes "PPK", and nothing in that string says it is an office
    # on Princeton Pike — so the model was inferring a fact the user already knew,
    # and Open-Meteo's IATA table was happy to make PPK mean Petropavl, Kazakhstan.
    # The phone answers an exact match itself and never calls here; this list is for
    # the cases it could not match on whole tokens ("PPK-3", "at PPK").
    # Abbreviation and town only. No coordinates: this server has no use for them.
    known: list[KnownPlace] = Field(default_factory=list, max_length=40)

    @field_validator("title", "location")
    @classmethod
    def _san(cls, v: str) -> str:
        return _clean(v, 120)

    @field_validator("start", "end")
    @classmethod
    def _san_date(cls, v: str) -> str:
        return v if re.fullmatch(r"\d{4}-\d{2}-\d{2}", v or "") else ""
