"""
app.py — Outfit Advisor DGX server (stateless).

POST /advice   {lat, lon, gender, style, day?, closet?} -> weather + outfit_text
               + structured outfit (+ closetUsed when closet[] was sent)
POST /packing  {lat, lon, start, end, type, styles[], closet?}
                                                        -> per-day trip forecast (or
               climate normals beyond the horizon) + a packing list from the closet
POST /classify {imageB64}                               -> clothing item metadata
POST /triage   {title, location, nights, start, end}    -> is this calendar entry a
               trip, and which CITY (so the app stops asking the user to confirm
               every candidate; 2026-08-14)
GET  /health                                            -> {ok, vllm}
GET  /version                                           -> the published APK's build
               metadata, so the app can offer an in-app update instead of the user
               sideloading by hand (2026-07-28)
GET  /apk                                               -> that APK's bytes

Privacy invariant: coordinates AND closet photos are NEVER written to disk or
logs. They live only as request-scoped locals and are discarded. The closet
itself lives on the phone; this server stays stateless. We log only coarse
outcome + timing — never lat/lon, never image bytes, never item labels.

For /packing the invariant extends further: the calendar event's title, notes,
attendees and location STRING never reach this server at all. The phone resolves
the destination to coordinates itself, so the server cannot learn the destination
by name. Trip DATES are also never logged — a real date range plus a destination
is identifying in a way /advice's day=0|1 never was.

Injection posture: gender/style are Literal vocabularies. Closet labels/colors
are user-editable free text that flows into the LLM prompt — they are length-
capped and character-sanitized here, and rendered inside a fenced data block
the prompt marks as untrusted (plan amendment 1, 2026-07-09).

Run (tailnet-bound — bind the Tailscale IP, NOT 0.0.0.0, so the LAN never sees it):
    uvicorn app:app --host 100.112.171.54 --port 8787 --no-access-log
"""

import asyncio
import base64
import datetime as dt
import logging
import time

import httpx
from fastapi import FastAPI, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware

import advisor
import cutout
import export
import engine
import limits
import llm
import local_llm
import packing as trippack  # the route below is itself named `packing`
import packlist
import rules
import ruleparse
import scale
import shopping as shopping_llm
import taste
import tripplan
import updates
import vocab
import weather
from schemas import (
    AdviceRequest,
    ClassifyRequest,
    ClimateRequest,
    ClosetItem,
    PackingRequest,
    RuleRequest,
    ShoppingRequest,
    TriageRequest,
    _clean,
)

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("outfit")

# PRIVACY: httpx logs each outbound request URL at INFO level — and the Open-Meteo
# URL contains lat/lon. Silence it so coordinates can never reach the logs.
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)

app = FastAPI(title="Outfit Advisor", version="0.1")
app.add_middleware(limits.BodyLimit)  # added before CORS, so CORS wraps its 413 (limits.py)

# The Capacitor WebView serves the app from https://localhost (Android) /
# capacitor://localhost (iOS); its POST preflight needs these CORS headers or the
# browser layer rejects the response. Native callers (WakeActivity) ignore CORS.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["https://localhost", "capacitor://localhost"],
    allow_methods=["GET", "POST"],
    # x-oa-client MUST be listed. A custom request header makes the WebView send a
    # CORS preflight, and a header missing from this list fails it with 400 — the
    # browser then blocks the POST, fetch() throws, and the app silently renders
    # "offline estimate". Adding the header for debugging (v1.6) therefore broke
    # every in-app advice request until 2026-08-14, while the native push, which
    # is not subject to CORS, kept working and hid it.
    allow_headers=["content-type", "x-oa-client"],
)


# The in-app update channel (/version, /apk); garment cutouts on white (2026-09-07).
app.include_router(updates.router)
app.include_router(cutout.router)
app.include_router(export.router)


@app.get("/health")
async def health():
    return {"ok": True, "vllm": await local_llm.serving()}


@app.post("/advice")
async def advice(req: AdviceRequest, x_oa_client: str = Header(default="?")):
    t0 = time.monotonic()
    # NB: req.lat / req.lon are used here but intentionally NEVER logged.
    try:
        w = weather.with_plan(await weather.forecast(req.lat, req.lon, req.day, req.tz), req.outUntil)
    except Exception as e:
        # PRIVACY: an httpx error message embeds the full Open-Meteo URL — lat/lon
        # included. Letting it propagate would put coordinates in the 500 traceback.
        # Log only the exception TYPE and return a coordinate-free error.
        log.warning("advice failed: weather fetch error (%s)", type(e).__name__)
        raise HTTPException(status_code=503, detail="weather unavailable") from None
    # Personal calibration: recommend against SHIFTED temps, but keep `w` — the real
    # forecast — for the response. The weather card and the notification header must
    # never show a temperature the user isn't actually going to walk out into.
    wc = engine.apply_temp_offset(w, req.tempOffset)
    outfit = engine.recommend(wc, req.gender, req.style)

    closet_used, by_model, declined = False, False, False
    picks = None
    text = None
    # Slots the wardrobe could not fill. Returned to the phone, which keeps a
    # running record of them — that record is the evidence /shopping reasons from,
    # rather than an opinion about what a wardrobe ought to contain.
    missing: list[str] = []
    if req.closet:
        items = [i.model_dump() for i in req.closet]
        prefs = taste.prefs(req, w, t0)
        result = await advisor.dress(wc, items, prefs, req.recent)
        if result is not None:
            text = result["text"]
            closet_used, by_model, declined = True, result.get("byModel", True), bool(result.get("declined"))
            # ONE advisor answers (2026-10-11): the notification's structured outfit
            # is the advisor's own — the garment's name, or the advisor's line for
            # an empty slot — never the catalogue engine's guess beside it.
            by_id = {i["id"]: i for i in items}
            for slot in vocab.CATEGORIES:
                item_id = result["picks"].get(slot)
                if item_id:
                    outfit[slot] = by_id[item_id]["label"]
                elif req.closetOnly or slot in result["cleared"]:
                    outfit[slot] = ("None — nothing in your closet for this"
                                    if slot in result["missing"] else "None needed")
                else:
                    # A slot the wardrobe could not fill carries the advisor's generic
                    # suggestion; any other empty slot is the phone's "None…" marker,
                    # or it would be drawn as a garment to wear.
                    outfit[slot] = (result["lines"].get(slot) or "None — nothing in your closet for this") \
                        if slot in result["missing"] else "None needed"
            outfit["tip"] = result["tip"] or outfit.get("tip")
            missing = result["missing"]
            # IDs are already validated against the sent closet — echo them so
            # the app can wear-log the exact items (plan amendment 2).
            picks = result["picks"]
        # result None -> honest generic fallback below, closetUsed stays False (plan 3 & 9)

    # The tickbox has to hold when things go WRONG, not only when they go right.
    # closet_outfit returns None on a malformed reply or an unreachable model, and
    # the fallback below is the rule engine — which dresses from a catalogue and
    # knows nothing about this wardrobe. Serving that to someone who has said "only
    # what I own" breaks the promise in exactly the case they cannot check.
    #
    # So the slots are emptied rather than filled with clothes that do not exist,
    # and every one of them is reported missing: on a day the advisor could not
    # answer, the wardrobe genuinely covered nothing.
    # `req.closet` is not required here. A wardrobe whose every item is in the wash
    # arrives as an empty list, and that is the day the promise matters most: the
    # honest answer is "nothing you own is wearable", not a catalogue.
    if req.closetOnly and not closet_used:
        # Three different mornings, told apart. None: the phone sent no closet at
        # all (the worker refused a stale or boundary payload) — the wardrobe is
        # fine, it just was not sent, and "nothing of yours is wearable" was a false
        # statement about it (push of 2026-09-08). []: everything really is in the
        # wash. A closet the model could not dress from: the advisor's fault.
        why = ("your closet wasn't available this morning — open the app for your own clothes"
               if req.closet is None
               else "nothing of yours is wearable today" if not req.closet
               else "the advisor couldn't answer just now")
        for slot in vocab.CATEGORIES:
            outfit[slot] = f"None — {why}"
        missing = []          # a failure is not evidence about the wardrobe
        # The TEXT as well, not only the structured outfit. outfit_text() writes
        # from a catalogue, and it is the notification's headline — emptying the
        # slots while the prose still says "wear a warm coat" would leave the
        # promise kept everywhere except the place the user actually reads.
        text = (f"• Nothing to suggest — {why}.\n"
                "• Your closet is set to 'complete', so nothing outside it is offered.")
        log.info("advice closet-only fallback: emptied slots and prose")
    vocab.fold_accessories(outfit, picks)

    # Who actually wrote the text. This used to be set to "llm" before the check
    # below, so the closet-only refusal above — which no model wrote — went out as
    # "llm", and so did its journal line (2026-09-06: `source=llm closetUsed=no
    # 0.44s`, with vLLM down). README documents `source` as the vLLM-reachable
    # indicator; it is wrong exactly when it matters unless it follows the text.
    if text:
        # "funnel": code alone, the model unreachable; "closest": it answered, declined all.
        source = ("llm" if by_model else "closest" if declined else "funnel") if closet_used else "none"
    else:
        text = await llm.outfit_text(wc, req.gender, req.style, req.occasion, req.skipped)
        source = "llm"
    if not text:
        text = engine.outfit_to_bullets(outfit)
        source = "rule-engine"

    dt = round(time.monotonic() - t0, 2)
    # Coarse, coordinate-free log line (closet size only — never item content).
    # tempOffset is a personal comfort scalar, not identifying — safe to log.
    # `src` says which client and which build called. Previously this had to be
    # inferred from whether a closet was attached — which is how a phone running a
    # three-versions-old build went unnoticed for two days (2026-08-11).
    log.info(
        # closetUsed is a YES/NO. Written as `closet=1/15` it read as a count of
        # surviving garments, and was read that way — including by a reader
        # diagnosing this very endpoint on 2026-08-30, who took `closet=1/15` for
        # "one item of fifteen made it through".
        "advice ok src=%s day=%s tz=%s wx=%s lo=%s hi=%s off=%s source=%s closetUsed=%s "
        "items=%s skipped=%s %.2fs",
        _clean(x_oa_client, 24) or "?",
        req.day,
        w.get("timezone"), w.get("provider", "?"),
        w["lo"],
        w["hi"],
        req.tempOffset,
        source,
        "yes" if closet_used else "no",
        len(req.closet or []),
        len(req.skipped),  # a count only: the reasons are the wearer's own words
        dt,
    )

    # tempOffset is echoed for the same reason closetUsed is: the app shows the user
    # what was actually applied rather than assuming the server honoured it.
    return {
        "weather": w,
        "outfit": outfit,
        "outfit_text": text,
        "source": source,
        "closetUsed": closet_used,
        "missing": missing,
        # The temperatures the outfit was planned around (morning; afternoon for all-day
        # layers): the phone judges a bought garment with THIS server's numbers.
        "planTemp": round(llm._plan_temp(wc), 1),
        "peakTemp": round(llm._peak_temp(wc, llm._plan_temp(wc)), 1),
        **taste.raw_temps(w),   # the real forecast's, for the phone's outfit log
        "picks": picks,
        "tempOffset": req.tempOffset,
    }


# How many of each category a trip needs lives in packing.py now, with the top-up
# that makes the number true and the wording for when the closet cannot (2026-09-07).
_needed = trippack.needed


@app.post("/packing")
async def packing(req: PackingRequest):
    t0 = time.monotonic()
    today = dt.date.today()
    # The traveller's own date wins when it is plausible: at the destination it can
    # be a day ahead of this server, and the remaining trip starts on THEIR today.
    if req.today is not None and abs((req.today - today).days) <= 2:
        today = req.today
    # A trip already under way is the one that most needs this: the suitcase is
    # declared from this list, and away from home there was no way to open it —
    # the server refused with "already started" (user, 2026-09-10, from Tokyo).
    # Only a trip already OVER is refused; a started one runs from today.
    if req.end < today:
        raise HTTPException(status_code=422, detail="trip is over")
    started = req.start < today
    start = max(req.start, today)

    horizon = today + dt.timedelta(days=weather.FORECAST_HORIZON_DAYS)
    truncated = False
    try:
        if start > horizon:
            # Beyond the forecast window entirely -> honest climate normals.
            wx = await weather.fetch_normals(req.lat, req.lon, start.isoformat(), req.end.isoformat())
        else:
            # Inside the window. A long trip may run PAST the horizon — clamp the
            # end and say so, rather than letting Open-Meteo 400 the whole request.
            end = min(req.end, horizon)
            truncated = end < req.end
            wx = await weather.forecast_range(req.lat, req.lon, start.isoformat(), end.isoformat(), req.tz)
    except Exception as e:
        # PRIVACY: the httpx error text embeds the Open-Meteo URL — lat/lon and the
        # trip dates included. Log the TYPE only, exactly as /advice does.
        log.warning("packing failed: weather fetch error (%s)", type(e).__name__)
        raise HTTPException(status_code=503, detail="weather unavailable") from None

    days, summary = wx["days"], wx["summary"]
    n = summary["nDays"]
    # Counts are sized by the WHOLE trip from today, not the ~15 forecast days: sized by
    # those, a 30-day trip under-packed (pre-push reviewer, 2026-09-07).
    trip_days = (req.end - start).days + 1

    pack, gaps, text, closet_used = [], [], None, False
    plan: list[dict] = []
    travel = trippack.is_travel(req.travelKm)   # a cabin at all; once there, only the way home
    if req.closet:
        items, felt = trippack.with_feedback([i.model_dump() for i in req.closet], days, summary,
                                             req.tempOffset, rules.clean_rules(req.rules))
        span = (start.isoformat(), req.end.isoformat())
        needs, on_trip = tripplan.needs_for(days, (span, req.type, list(req.styles)),
                                            [o.model_dump(mode="json") for o in req.occasions], (travel, started))
        trip = packlist.Trip(req.gender, tuple(req.styles), req.type, travel=travel, started=started,
                             days=trip_days, rules=tuple(rules.clean_rules(req.rules)), on_trip=on_trip)
        if (result := await packlist.packing_list(*felt, trip, items)) is not None:
            pack, gaps, text, closet_used = result["pack"], result["gaps"], result["text"], True
            # The model lists at most two per category; the COUNT is made here, from the
            # wardrobe (user, 2026-09-07: "cannot be survived with 2 pants").
            lo, hi = trippack.trip_range(felt[1])
            before, gone = trippack.counts(pack), trippack.too_thin(pack, items, lo, hi)
            pack = trippack.top_up(pack, items, trip_days, list(req.styles), (lo, hi), rules.clean_rules(req.rules))
            # The bullets predate the repair: say what changed, or text and list disagree.
            added = trippack.topup_line(before, trippack.counts(pack), trip_days, gone)
            if added and text:
                text = f"• {added}\n{text}"
            who = (rules.clean_rules(req.rules), req.gender, trip_days)   # one coat if short
            budget = (t0 + tripplan.PLAN_BY_S, text, (summary["mode"], tuple(req.styles)))   # planpack.covers
            plan, text = await asyncio.to_thread(tripplan.mornings, felt[0][:len(needs)], needs,
                                                 trippack.plannable(items, gone, (lo, hi)), pack, who, budget)

            # Capacity reconciliation. The LLM cannot pack more than the user owns
            # (llm.py clamps qty), so a shortfall shows up as SILENCE — a 14-day
            # trip quietly packing 8 tops. Surface it as a real gap.
            #
            # Key off what the wardrobe HAS, not off what the model chose to pack:
            # a shortfall is a fact about the closet. (First cut gated this on
            # `have <= got` and stayed silent whenever the model under-packed —
            # exactly the case the check exists to catch. Caught by T1 test 4.)
            for cat in ("inner", "base", "bottoms", "footwear"):
                want = _needed(cat, trip_days)
                # What suits THIS trip's weather, not everything owned: five pairs of
                # shorts are no answer to a January week.
                have = sum(i["availableCount"] for i in trippack.wearable_for(items, cat, lo, hi))
                if have < want:
                    # Says how often to wash, not just that a wash is needed; the
                    # phone shows these under "Short for the trip", not "You don't own".
                    # REPLACES whatever the model said about this category — two
                    # entries for one shortfall can contradict each other (the
                    # pre-push reviewer, 2026-09-07).
                    gaps = [g for g in gaps if g["category"] != cat]
                    gaps.append({"category": cat, "need": trippack.shortfall(cat, have, want, trip_days)})
        # result None -> honest generic fallback below, closetUsed stays False.

    if not text:
        # Generic packing: the trip's WORST case via the rule engine, calibrated too.
        worst = {
            "morning": None,
            "lo": summary["loMin"],
            "hi": summary["hiMax"],
            "swing": summary["swing"],
            "rain": max(d["rain"] for d in days),
            "wind": summary["windMax"],
            "isSnow": summary["isSnow"],
            "isRain": summary["isRain"],
            "code": max(days, key=lambda d: d["rain"])["code"],
        }
        text = engine.outfit_to_bullets(engine.recommend(engine.apply_temp_offset(worst, req.tempOffset),
                                                         req.gender, req.styles[0]))

    dt_s = round(time.monotonic() - t0, 2)
    # Coarse log ONLY. No coords (as /advice). And no DATES — a real date range plus
    # a destination is itself identifying, unlike /advice's day=0|1.
    log.info(
        "packing ok n=%s mode=%s closetUsed=%s items=%s gaps=%s %.2fs",
        n,
        summary["mode"],
        "yes" if closet_used else "no",
        len(req.closet or []),
        len(gaps),
        dt_s,
    )

    return {
        "trip": {"nDays": trip_days, "forecastDays": n, "type": req.type, "styles": req.styles,
                 "truncated": truncated, "started": started},
        "forecast": {"mode": summary["mode"], "days": days, "summary": summary},
        "pack": pack,
        "gaps": gaps,
        "packing_text": text,
        "closetUsed": closet_used,
        # The first mornings, decided before leaving; day 1 marked when it is a
        # travel day. Empty when no closet was sent or the model named nothing packed.
        "plan": plan,
        "travel": travel,
    }


@app.post("/shopping")
async def shopping(req: ShoppingRequest, x_oa_client: str = Header(default="")):
    """What is worth adding to the wardrobe, argued from what actually went wrong.

    The user asked for this weekly (2026-08-27). The temptation is to ask a model
    "what should they buy?", which produces a catalogue — a model asked that always
    has an answer. So it is handed evidence instead: the slots the advisor could not
    fill, the weather on those mornings, the thermal calibration, and the bans. A
    wardrobe with no gaps is told it has none.

    PRIVACY: the same posture as everywhere else. Item labels and the gap counts are
    used and discarded; nothing is written down, and the log carries only how many
    suggestions came back.
    """
    t0 = time.monotonic()
    items = [i.model_dump() for i in (req.closet or [])]
    out = await shopping_llm.shopping_list(
        items,
        [g.model_dump() for g in req.gaps],
        rules.clean_rules(req.rules),
        {"tempOffset": req.tempOffset},
    )
    dt = round(time.monotonic() - t0, 2)
    if out is None:
        log.info("shopping failed src=%s %.2fs", _clean(x_oa_client, 24) or "?", dt)
        raise HTTPException(503, "Couldn't work out any suggestions just now.")
    log.info("shopping ok src=%s n=%s gaps=%s %.2fs",
             _clean(x_oa_client, 24) or "?", len(out["suggestions"]), len(req.gaps), dt)
    return out


@app.post("/rule")
async def rule(req: RuleRequest):
    """Turn one line of feedback into a rule this server can CHECK.

    "I got white V-neck inner + white T recommendation. this combination shall be
    banned." (user, 2026-08-24)

    The model reads that sentence once, here, and never again — everything after is
    rules.violations(), a table lookup. That split is the point. The PPK week was a
    long demonstration that a model is excellent at reading a sentence and
    unreliable at remembering it on every future generation, and a prohibition that
    holds most mornings is not a prohibition.

    Returns 422 when the feedback cannot be turned into something enforceable. That
    is the honest answer: a rule stored but unenforceable would leave the user
    believing the advisor had been told.

    PRIVACY: the sentence is used and discarded. Only the shape of the outcome is
    logged — never what the rule says, which is a statement about what somebody
    wears.
    """
    t0 = time.monotonic()
    parsed = await ruleparse.parse_rule(req.text, req.brands)
    dt = round(time.monotonic() - t0, 2)
    if not parsed:
        log.info("rule not understood %.2fs", dt)
        raise HTTPException(422, "Couldn't turn that into a rule.")
    log.info("rule ok kind=%s %.2fs", parsed["kind"], dt)
    return parsed


@app.post("/triage")
async def triage(req: TriageRequest, x_oa_client: str = Header(default="")):
    """Is this calendar entry a trip, and to which city?

    PRIVACY: the entry's text is used and discarded. Nothing about it is logged —
    not the title, not the location, not the resolved city, not the dates. A title
    plus a date range is far more identifying than anything else this server sees,
    which is why the log line carries only the outcome shape.
    """
    t0 = time.monotonic()
    out = await llm.triage_event(req.title, req.location, req.nights, req.start, req.end,
                                 known=[k.model_dump() for k in req.known])
    dt = round(time.monotonic() - t0, 2)
    if out is None:
        log.info("triage failed %.2fs", dt)
        raise HTTPException(status_code=503, detail="could not judge this entry")
    # `src` is the build that called, same as /advice logs. Without it, a report of
    # "the calendar is still wrong" cannot be told apart from "the phone never got
    # the fix" — which cost a whole round of shipping to the wrong problem
    # (2026-08-23). Still no event text: only which client, and the outcome shape.
    log.info("triage ok src=%s isTrip=%s hasCity=%s conf=%.2f %.2fs",
             _clean(x_oa_client, 24) or "?",
             out["isTrip"], bool(out["city"]), out["confidence"], dt)
    return out


@app.post("/climate")
async def climate(req: ClimateRequest):
    """The three anchors the warmth scale hangs on, for a home area.

    Called ONCE by the phone, when the home area is set or changed, and cached
    there: this is the most expensive call the server makes (ten years of daily
    archive — see weather.fetch_climate_anchors) and the answer moves on the scale
    of decades. Stateless like the rest — the coordinates are used for the fetch
    and kept nowhere.
    """
    t0 = time.monotonic()
    try:
        out = await weather.fetch_climate_anchors(req.lat, req.lon)
    except ValueError as e:
        # Not enough archive to call it a climate. A refusal, so the phone keeps the
        # absolute scale rather than anchoring every garment it owns to noise.
        log.warning("climate: %s (%.1fs)", e, time.monotonic() - t0)
        raise HTTPException(status_code=503, detail=str(e)) from None
    except httpx.HTTPError as e:
        log.warning("climate: archive unreachable (%s)", type(e).__name__)
        raise HTTPException(status_code=502, detail="climate archive unreachable") from None
    log.info("climate: cold=%.1f avg=%.1f hot=%.1f from %d years (%.1fs)",
             out["cold"], out["avg"], out["hot"], out["years"], time.monotonic() - t0)
    return out


@app.post("/classify")
async def classify(req: ClassifyRequest):
    t0 = time.monotonic()
    # Tolerate a data-URI prefix; validate it IS base64 before shipping to vLLM.
    b64 = req.imageB64.split(",", 1)[-1].strip()
    try:
        base64.b64decode(b64[:400], validate=True)
    except Exception:
        raise HTTPException(status_code=422, detail="imageB64 is not valid base64") from None

    wearers_scale = scale.from_anchors(req.climate)
    raw = await llm.classify_image(b64, wearers_scale)
    if raw is None:
        log.warning("classify failed: LLM unavailable or non-JSON (%.2fs)", time.monotonic() - t0)
        raise HTTPException(status_code=502, detail="classification unavailable")

    # Re-validate the LLM's output through the same schema as incoming closet
    # items — one sanitization path for both directions.
    #
    # group/roles/type are FORWARDED, not dropped. The prompt has asked for `group`
    # and `roles` since 2026-08-10, but this constructor never passed them on, so
    # the validator re-derived both from `category` and every classified item came
    # back with roles=[category] — the seasonal-role feature the model was already
    # answering correctly was thrown away one line before it reached the phone, and
    # the folder was re-derived from the single riskiest guess in the answer.
    # reconcile() in _derive still has the last word, so forwarding adds no trust in
    # the model's output.
    raw_type = str(raw.get("type") or "") or None
    # The type is the narrowest thing the model said about this garment, so where it
    # answered nothing usable for warmth/formality, the type's defaults are a better
    # source than the bare 3/["casual"] fallbacks. FILL only — a stated value is
    # about THIS garment, and the table only knows the average one.
    said = int(raw.get("warmth") or 0) or None
    # USABLE, by the same test apply_type_defaults applies. `said is not None` was
    # not that test: a model answering 99 has said something, the table then quietly
    # replaced it, and the replacement — written in absolute units — was stamped as
    # graded against the wearer's year. Raised by the pre-push reviewer, 2026-08-31.
    usable = said in (1, 2, 3, 4, 5)
    warmth, formality = vocab.apply_type_defaults(
        vocab.normalize_type(raw_type, vocab.canonical_group(raw.get("group"))),
        said,
        [f for f in (raw.get("formality") or []) if f in vocab.STYLES],
    )
    # Which scale that number ended up on. The model was told the wearer's degrees —
    # but only if it ANSWERED: where it did not, TYPE_DEFAULTS filled the number, and
    # that table is written in the absolute units it always was. Stamping those
    # "home" would put a whole class of garments on a ruler nothing measured them
    # with.
    graded_on = scale.HOME if (wearers_scale and usable) else scale.ABSOLUTE
    anchors = ([wearers_scale.cold, wearers_scale.avg, wearers_scale.hot]
               if graded_on == scale.HOME and wearers_scale else None)
    try:
        item = ClosetItem(
            id="pending-0000",  # phone assigns the real uuid on save
            label=str(raw.get("label") or ""),
            category=raw.get("category"),
            group=vocab.canonical_group(raw.get("group")),
            type=raw_type,
            roles=[r for r in (raw.get("roles") or []) if r in vocab.CATEGORIES],
            colors=[str(c) for c in raw.get("colors") or [] if str(c).strip()][:3],
            warmth=warmth,
            formality=formality,
            waterproof=bool(raw.get("waterproof")),
            warmthScale=graded_on,
            warmthAnchors=anchors,
            brand=raw.get("brand"), sleeve=raw.get("sleeve"),
            pattern=raw.get("pattern"), fabric=raw.get("fabric"),
            level=raw.get("level"), material=raw.get("material"), gauge=raw.get("gauge"),
        )
    except Exception:
        log.warning("classify failed: LLM output failed validation (%.2fs)", time.monotonic() - t0)
        raise HTTPException(status_code=502, detail="classification unusable") from None

    # Coarse log: outcome + timing only — never the image, never the label.
    log.info("classify ok %.2fs", time.monotonic() - t0)
    d = item.model_dump()
    d.pop("id")
    d.pop("availableCount")
    return d
