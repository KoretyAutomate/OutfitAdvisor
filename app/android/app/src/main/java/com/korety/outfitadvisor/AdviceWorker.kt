package com.korety.outfitadvisor

import android.app.NotificationManager
import android.content.Context
import androidx.work.BackoffPolicy
import androidx.work.OneTimeWorkRequest
import androidx.work.OneTimeWorkRequestBuilder
import androidx.work.OutOfQuotaPolicy
import androidx.work.Worker
import androidx.work.WorkerParameters
import org.json.JSONArray
import org.json.JSONObject
import java.io.IOException
import java.net.HttpURLConnection
import java.net.MalformedURLException
import java.net.URL
import java.util.concurrent.TimeUnit

/**
 * Does the slow half of the morning push: POST /advice, then notify.
 *
 * WHY THIS EXISTS (the bug it fixes, found 2026-08-02 from the server log):
 * WakeActivity used to do the POST itself, guarded by an 11-second watchdog and a
 * 9-second read timeout. Real requests take 20-30s — the DGX runs a 122B model and
 * the closet path measured 26.19s and 29.18s. So the watchdog ALWAYS won: the user
 * got "Tap to check what to wear" every single morning, and in 30 days the server
 * never logged one request from this path. It was not flaky, it could not succeed.
 *
 * Splitting it fixes both halves at once: the visible wake screen now only does the
 * fast thing it exists for (a foreground GPS read) and finishes in ~2s instead of
 * hanging on the lock screen, while the LLM call gets as long as it needs here.
 *
 * PRIVACY — why coordinates are NOT passed as WorkManager input Data:
 * WorkManager PERSISTS input Data to its own SQLite database. Putting lat/lon there
 * would write coordinates to disk and break the locked RAM-only invariant. They are
 * handed over in process memory instead (LocationHandoff) and cleared on read. If
 * the process died in between, the handoff is empty and we re-read location here —
 * legitimate now that the app holds ACCESS_BACKGROUND_LOCATION (2026-07-15).
 */
class AdviceWorker(context: Context, params: WorkerParameters) : Worker(context, params) {

    override fun doWork(): Result {
        // The one thing that runs every day without the app being opened, so the
        // updater gets scheduled even if v1.60 arrived and was never launched.
        UpdateWorker.schedule(applicationContext)
        val fix = acquireLocation()
            ?: run {
                // Say WHICH step failed. "Tap to check what to wear" told the user
                // nothing, so three rounds of debugging went on server logs and
                // inference instead of the phone just reporting it (2026-08-11).
                postFallback(
                    when {
                        // A second attempt only ever exists because the first HAD a
                        // fix and the network failed. If the fix is gone by now (it
                        // aged out, or the process was recycled in between) the
                        // cause of the missed morning is still the network.
                        runAttemptCount > 0 -> UNREACHABLE_MSG
                        !LocationReader.hasPermission(applicationContext) ->
                            "Location permission is off — tap to fix."
                        else -> "Couldn't get your location this morning — tap to retry."
                    }
                )
                return Result.success()   // a missed morning is not worth a retry storm
            }

        val prefs = applicationContext.getSharedPreferences("CapacitorStorage", Context.MODE_PRIVATE)
        val base = (prefs.getString("oa.baseUrl", DEFAULT_BASE) ?: DEFAULT_BASE).trimEnd('/')
        val gender = prefs.getString("oa.gender", "man") ?: "man"
        // Office, WFH or a day off, and the style for it (user, 2026-10-12).
        val occasion = dayKind(prefs, DayOff.today(applicationContext) != null)
        val style = styleFor(prefs, occasion)
        val offset = prefs.getString(FeedbackReceiver.KEY_OFFSET, "0")?.toDoubleOrNull() ?: 0.0

        // Stamped when the wardrobe snapshot goes out, not when the answer lands — the
        // app compares this against the moment a suitcase was declared, and one
        // declared while the request is in flight is NEWER than this advice
        // (2026-09-10; the web request path stamps itself the same way).
        val requestedAt = System.currentTimeMillis()
        val advice = when (val r = fetchAdvice(base, fix.first, fix.second, gender, style, occasion, offset)) {
            is Fetch.Ok -> r.advice
            is Fetch.Transient, is Fetch.WeatherDown -> {
                if (runAttemptCount < MAX_RETRIES) {
                    // ONE more try, RETRY_DELAY_MS out (see request()). Bounded so it
                    // cannot become the retry storm the fallback below exists to
                    // avoid. The fix goes back into the in-process handoff so the
                    // retry can use it without a second GPS read; it is RAM-only and
                    // aged out by LocationHandoff, so the privacy invariant holds. If
                    // the process dies in between, the retry reads location itself
                    // when background location is granted, as it always could.
                    LocationHandoff.put(fix.first, fix.second)
                    // Nothing is being fetched for the next two minutes, and the
                    // retry's own outcome posts (or cancels) whatever comes next.
                    val nm = applicationContext.getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
                    nm.cancel(AlarmReceiver.WAKE_NOTIF_ID)
                    return Result.retry()
                }
                // No answer: the overwhelmingly common cause is the phone being unable
                // to reach the DGX while asleep — Doze deferring network, or Tailscale
                // down. Name it. An answer of "weather unavailable" is NOT that, and
                // saying so sent the user to Tailscale for nothing (2026-12-01).
                postFallback(if (r is Fetch.WeatherDown) WEATHER_DOWN_MSG else UNREACHABLE_MSG)
                return Result.success()
            }
            is Fetch.Failed -> {
                // The server answered and the answer was unusable. A second try
                // would get the same answer, so none is made.
                postFallback(r.msg)
                return Result.success()
            }
        }

        // "funnel": the closet outfit was chosen by the server's rules alone, the model
        // unreachable (2026-10-20) — said in words, and without the "AI ·" credit.
        val attribution = when (advice.source) {
            "llm" -> "AI · 122B"
            "funnel" -> "your closet · AI unavailable"
            "closest" -> "AI · closest match"   // answered, declined every option (2026-12-02)
            else -> "AI · ${advice.source}"
        }
        val header = buildString {
            advice.emoji?.takeIf { it.isNotBlank() }?.let { append(it).append("  ") }
            if (advice.lo != null && advice.hi != null) append("${advice.lo}–${advice.hi}°  ")
            append("Today's outfit")
        }
        // Written BEFORE the notification is posted: the user can tap it immediately,
        // and the app must already have the advice when it opens.
        persistToday(prefs, advice, requestedAt, occasion, style)
        OutfitNotification.post(
            applicationContext, header,
            advice.text.ifBlank { "Tap to see today's outfit." },
            attribution,
            withFeedback = advice.text.isNotBlank(),
            // Only closet advice names garments to log — the app's "Wearing it"
            // has the same rule (renderOutfit: res.closetUsed && res.picks).
            wearPicks = advice.raw?.takeIf { it.optBoolean("closetUsed", false) }
                ?.optJSONObject("picks"),
            wearContext = advice.raw?.let { OutfitLog.context(it, occasion) }
        )
        return Result.success()
    }

    /**
     * Get a fix, by whichever route this device actually allows.
     *
     * Order matters and depends on the background-location grant:
     *  - "Allow all the time" → read it here, directly. No activity involved, so a
     *    locked phone is no obstacle. This is the path that makes the push work
     *    when the phone is asleep.
     *  - only "while using the app" → we CANNOT read location from here. The only
     *    legitimate source is the visible WakeActivity, which the FSI may be
     *    starting right now. Wait briefly for its handoff instead of failing
     *    instantly — the receiver enqueues us before posting that notification, so
     *    without this grace period we would always lose the race.
     */
    private fun acquireLocation(): Pair<Double, Double>? {
        LocationHandoff.take()?.let { return it }

        if (LocationReader.hasBackgroundPermission(applicationContext)) {
            LocationReader.readBlocking(applicationContext)?.let { return it }
        }

        // Either background location is missing, or the direct read failed.
        // WakeActivity is our remaining hope; give it a chance to hand one over.
        // Not on a retry: the wake screen ran minutes ago and nothing is coming.
        return LocationHandoff.await(if (runAttemptCount == 0) HANDOFF_GRACE_MS else 0L)
    }

    private fun postFallback(reason: String) {
        // No advice to rate, so no feedback buttons — see OutfitNotification.post.
        OutfitNotification.post(applicationContext, "Today's outfit", reason, null,
                                withFeedback = false)
    }

    private data class Advice(
        val text: String, val source: String,
        val hi: Int?, val lo: Int?, val emoji: String?,
        /** The whole response, so the app can show what the push already worked out. */
        val raw: JSONObject?
    )

    /** Outcome of the /advice call. Transient and WeatherDown are worth a second attempt. */
    private sealed class Fetch {
        class Ok(val advice: Advice) : Fetch()
        /** No answer at all: could not connect, name lookup failed, or the socket timed out. */
        object Transient : Fetch()
        /** The server answered 503 "weather unavailable": both forecasts were down
         *  (2026-12-01). An overload can clear in the two minutes before the retry. */
        object WeatherDown : Fetch()
        /** An answer that was no good, or a request that could not be made; `msg` says which. */
        class Failed(val msg: String) : Fetch()
    }

    /**
     * Write today's advice where the web layer looks for it.
     *
     * The morning push had the answer at 06:45 and the app threw it away: opening it
     * showed a blank page, and getting the same advice back meant another 30-second
     * round trip (user, 2026-08-24). SharedPreferences named "CapacitorStorage" IS
     * the Preferences plugin's own store, so writing here is writing to the same box
     * `prefGet("oa.today")` reads from — no bridge, no message, and it works while
     * the app is not running, which is the whole point.
     *
     * The shape is the RAW /advice response plus a day stamp, because index.html's
     * saveToday() writes the same shape from the other side and the two must agree.
     * Stamped with the DAY: yesterday's advice is not stale, it is wrong.
     *
     * `place` is deliberately absent. This worker knows the coordinates and the
     * privacy rule is that they are never persisted; the app fills in its own label.
     */
    private fun persistToday(
        prefs: android.content.SharedPreferences, a: Advice, requestedAt: Long,
        occasion: String, style: String
    ) {
        val raw = a.raw ?: return
        try {
            val out = JSONObject()
                .put("day", today())
                .put("at", requestedAt)
                .put("how", "push")
                // What the advice was ASKED for — the values sent, not re-read after
                // the answer — so the app re-uses it only for the same kind of day
                // and style (user and pre-push reviewer, 2026-10-12).
                .put("occasion", occasion)
                .put("style", style)
                .put("weather", raw.opt("weather"))
                .put("outfit", raw.opt("outfit"))
                .put("outfit_text", raw.optString("outfit_text", a.text))
                .put("source", a.source)
                .put("picks", raw.opt("picks"))
                .put("closetUsed", raw.optBoolean("closetUsed", false))
                // The slots the wardrobe could not fill. Carried here rather than
                // written into oa.gaps directly: the recording rules — one entry
                // per slot per DAY, expiry, the complete-closet gate — live in
                // index.html, and a Kotlin twin of them would be one more place for
                // the same logic to drift. The app records them next time it opens,
                // which is the only time anyone can act on them anyway.
                .put("missing", raw.opt("missing"))
                // The temperature the server planned around, so the app can later
                // judge whether a bought garment answers this morning's gap using
                // the server's own number rather than a second derivation of it.
                .put("planTemp", raw.opt("planTemp"))
                .put("peakTemp", raw.opt("peakTemp"))
                // The real forecast's, before calibration: what the outfit log keeps
                // when the app logs this advice (2026-11-14). Twin of saveToday.
                .put("rawPlanTemp", raw.opt("rawPlanTemp"))
                .put("rawPeakTemp", raw.opt("rawPeakTemp"))
            prefs.edit().putString(KEY_TODAY, out.toString()).apply()
            queueGaps(prefs, raw, out.getString("day"))
        } catch (e: Exception) {
            // Losing the copy must never cost the notification the user is waiting for.
        }
    }

    private fun fetchAdvice(
        base: String, lat: Double, lon: Double,
        gender: String, style: String, occasion: String, tempOffset: Double
    ): Fetch {
        var conn: HttpURLConnection? = null
        return try {
            val body = JSONObject()
                .put("lat", lat).put("lon", lon)
                .put("gender", gender).put("style", style).put("day", 0)
                .also { b -> if (occasion.isNotEmpty()) b.put("occasion", occasion) }
                .put("tempOffset", tempOffset.coerceIn(-6.0, 6.0))
                // The phone's zone, for the server's backup forecast, which speaks UTC.
                .put("tz", java.util.TimeZone.getDefault().id)
                .also { b -> EveningOut.until(applicationContext)?.let { b.put("outUntil", it) } }
                .also { attachWardrobe(it) }
                .also { b -> recentSkips().takeIf { it.length() > 0 }?.let { b.put("skipped", it) } }
                .toString()
            conn = (URL("$base/advice").openConnection() as HttpURLConnection).apply {
                requestMethod = "POST"
                connectTimeout = 10_000
                // Measured 26-29s on the closet path; a 122B behind a shared vLLM can
                // spike well past that. There is no visible UI waiting on this now,
                // so a generous ceiling costs nothing. 570 s since 2026-10-23: the server
                // may try every combination for up to 540 s, and WorkManager stops a
                // worker at ten minutes.
                readTimeout = 570_000
                doOutput = true
                setRequestProperty("Content-Type", "application/json")
                // Identify the caller and its build. Without this, "did the morning
                // push reach the server?" had to be inferred from whether a closet
                // was attached — which is how a phone running a three-versions-old
                // build went unnoticed for two days (2026-08-11).
                setRequestProperty("X-OA-Client", "push/" + appVersion())
            }
            conn.outputStream.use { it.write(body.toByteArray(Charsets.UTF_8)) }
            val code = conn.responseCode
            if (code != 200) {
                // Read what the server said: a 503 naming the weather is the forecast
                // providers, not the DGX and not the network (2026-12-01).
                val said = try { conn.errorStream?.bufferedReader()?.use { it.readText() } } catch (e: Exception) { null }
                return failureOf(code, said)
            }
            val o = JSONObject(conn.inputStream.bufferedReader().use { it.readText() })
            val w = o.optJSONObject("weather")
            Fetch.Ok(Advice(
                text = o.optString("outfit_text", ""),
                source = o.optString("source", "llm"),
                hi = w?.takeIf { it.has("hi") }?.optInt("hi"),
                lo = w?.takeIf { it.has("lo") }?.optInt("lo"),
                emoji = w?.optString("emoji"),
                raw = o
            ))
        } catch (e: MalformedURLException) {
            // A bad base URL is an IOException by type but not transient by nature,
            // and the server was never asked: the request could not reach it.
            Fetch.Failed(UNREACHABLE_MSG)
        } catch (e: IOException) {
            // Connect refused, unknown host, socket timeout: the request never got
            // an answer. This is the only outcome a second attempt can change.
            Fetch.Transient
        } catch (e: Exception) {
            // It answered 200 with a body that did not parse.
            Fetch.Failed(SERVER_ERROR_MSG)
        } finally {
            conn?.disconnect()
        }
    }

    private fun failureOf(code: Int, body: String?): Fetch =
        if (isWeatherDown(code, body)) Fetch.WeatherDown else Fetch.Failed(SERVER_ERROR_MSG)

    /**
     * Append this morning's unfilled slots to a queue the app drains on next open.
     *
     * oa.today holds ONE day and is overwritten by the next push, so somebody who
     * reads the notification and does not open the app loses every morning but the
     * last — and can never reach the week of evidence the shopping list needs. The
     * usage pattern that defeated it is the ordinary one.
     *
     * A QUEUE, not the gap store itself. The recording rules — one entry per slot
     * per day, expiry, the complete-closet gate, whether a withheld garment was
     * even suitable — live in index.html and depend on the wardrobe, which this
     * worker does not have. Writing raw observations here and letting the app judge
     * them keeps one implementation of those rules.
     *
     * Bounded: past PENDING_MAX days the oldest go, because an app unopened for
     * three months has bigger problems than its evidence queue.
     */
    /** Item ids attached to this morning's request — see attachWardrobe. */
    private var sentIds: JSONArray? = null

    private fun queueGaps(prefs: android.content.SharedPreferences,
                          raw: JSONObject, day: String) {
        try {
            val missing = raw.optJSONArray("missing") ?: return
            if (missing.length() == 0) return
            val w = raw.optJSONObject("weather") ?: return
            val queue = try {
                JSONArray(prefs.getString(KEY_GAPS_PENDING, "[]") ?: "[]")
            } catch (e: Exception) { JSONArray() }
            // One entry per day: a retry the same morning must not count twice.
            val out = JSONArray()
            for (i in 0 until queue.length()) {
                val e = queue.optJSONObject(i) ?: continue
                if (e.optString("day") != day) out.put(e)
            }
            out.put(
                JSONObject()
                    .put("day", day)
                    .put("missing", missing)
                    .put("lo", w.opt("lo"))
                    .put("hi", w.opt("hi"))
                    .put("planTemp", raw.opt("planTemp"))
                    .put("peakTemp", raw.opt("peakTemp"))
                    .put("sent", sentIds ?: JSONArray())
            )
            val trimmed = JSONArray()
            val from = maxOf(0, out.length() - PENDING_MAX)
            for (i in from until out.length()) trimmed.put(out.get(i))
            prefs.edit().putString(KEY_GAPS_PENDING, trimmed.toString()).apply()
        } catch (e: Exception) {
            // Losing the queue must never cost the notification.
        }
    }

    /**
     * Put the wardrobe and the wearer's rules on the morning request.
     *
     * This request had been carrying NEITHER, so the one that matters most — the
     * 06:45 push, the whole point of the app — was generic advice, with a
     * prohibition the server had never been told about. It is also why the server
     * logged `closet=0/0` on every push while the app's own requests carried 17
     * items (2026-08-24).
     *
     * Read, not computed. Availability depends on the wear log, the cooldown and
     * whether a trip is under way; a Kotlin twin of that arithmetic would be a
     * fourth place for the same rules to drift, and this project has paid for twin
     * drift before. index.html writes `oa.pushPayload` whenever any of its inputs
     * change, and on every launch.
     *
     * A stale payload is REFUSED rather than sent. Items come back from the laundry
     * on a timer, so an old copy under-reports what is wearable — which is the safe
     * direction, but past a few days it stops describing the wardrobe at all, and
     * generic advice is honester than confidently dressing someone from last week's.
     */
    /**
     * The wardrobe as of NOW, not as of when the app wrote it (laundry loads,
     * 2026-10-03). Laundry washed at 21:00 is dry by the 05:00 push, but the count
     * the app stamped at 21:00 still has it in the wash. So each garment carries
     * `freeAt` — when each held unit comes free (dry, or off the passive timer) —
     * and the ones with nothing free yet travel in `pending`. A unit whose time has
     * passed is counted back in here; nothing else is computed, so the rules stay in
     * one place (index.html) and this only reads the clock against them.
     *
     * A payload from a build without these fields has none to add, and passes
     * through unchanged.
     */
    private fun freedBy(now: Long, closet: JSONArray, pending: JSONArray?): JSONArray {
        val out = JSONArray()
        for (src in listOfNotNull(closet, pending)) {
            for (i in 0 until src.length()) {
                val o = src.optJSONObject(i) ?: continue
                val times = o.optJSONArray("freeAt")
                var n = o.optInt("availableCount", 0)
                if (times != null) for (k in 0 until times.length())
                    if (times.optLong(k, Long.MAX_VALUE) <= now) n++
                o.remove("freeAt")
                if (n < 1) continue
                o.put("availableCount", minOf(n, 99))
                out.put(o)
            }
        }
        return out
    }

    /** Local calendar days between two times. Twin of recentWorn in index.html. */
    private fun daysAgo(then: Long, now: Long): Int {
        fun start(t: Long) = java.util.Calendar.getInstance().apply {
            timeInMillis = t
            set(java.util.Calendar.HOUR_OF_DAY, 0); set(java.util.Calendar.MINUTE, 0)
            set(java.util.Calendar.SECOND, 0); set(java.util.Calendar.MILLISECOND, 0)
        }.timeInMillis
        return Math.round((start(now) - start(then)) / 86_400_000.0).toInt()
    }

    private fun attachWardrobe(body: JSONObject) {
        try {
            val prefs = applicationContext
                .getSharedPreferences("CapacitorStorage", Context.MODE_PRIVATE)
            // Read from its OWN preference, before anything below can return. The
            // flag is a standing instruction about the wardrobe — it does not go
            // stale with a snapshot, and every one of the rejections below (no
            // payload, too old, past a trip boundary, nothing wearable) is a
            // morning when generic catalogue advice would break the promise most
            // quietly. The app writes this key whenever the tickbox changes.
            val complete = prefs.getString(KEY_CLOSET_COMPLETE, "0") == "1"
            if (complete) body.put("closetOnly", true)
            // Wears the notification queued that the app has not folded in yet: applied
            // here, at fire time, because the receiver never writes the app's snapshot
            // (one writer per key, 2026-10-11).
            val stored = prefs.getString(KEY_PUSH_PAYLOAD, null) ?: return
            val raw = FeedbackReceiver.applyNativeWears(stored, FeedbackReceiver.nativeQueue(prefs),
                System.currentTimeMillis()) ?: stored
            val p = JSONObject(raw)
            val age = System.currentTimeMillis() - p.optLong("at", 0L)
            if (age !in 0..PUSH_PAYLOAD_MAX_AGE_MS) return
            // A trip boundary invalidates the payload ABRUPTLY, in a way age cannot
            // see: closetPayload() answers "the suitcase" on a trip and "the
            // wardrobe" otherwise, so one written at home the evening before a
            // departure is hours old and describes clothes 800 km away. The app
            // stamps the last day its answer applies; past that, send nothing and
            // let the advice be generic rather than confidently wrong.
            // EXCLUSIVE. The stamp is the first day the payload is wrong, and it is
            // already wrong on that day: one stamped with a trip's departure date
            // describes the home wardrobe on the morning of the flight. `>=`, and
            // the field is named for the boundary so it cannot be misread as the
            // last good day.
            val validBefore = p.optString("validBefore", "")
            if (validBefore.isNotEmpty() && today() >= validBefore) return
            val closet = freedBy(System.currentTimeMillis(),
                p.optJSONArray("closet") ?: return, p.optJSONArray("pending"))
            // A valid payload with NOTHING wearable is sent as an EMPTY closet, not
            // omitted, ONLY when the closet is marked complete: then the server
            // tells "everything is in the wash" ([]) apart from "the phone did not
            // send its closet" (absent) — the refusals above stay absent, and this
            // must not read like one of them (2026-09-08).
            // Not complete, an empty list says nothing — the wardrobe may simply
            // not be photographed yet — and the app's own request (getAdvice:
            // `if(cl.length||closetComplete) body.closet=cl`) omits it. The push
            // sent [] regardless, so the same morning could get different advice
            // depending on which of the two asked (2026-10-11). Twin of that line.
            if (closet.length() == 0) {
                if (complete) body.put("closet", closet)
                return
            }
            body.put("closet", closet)
            // Remember WHICH items went. A gap only excuses itself when something
            // that could have filled the slot was held back, and the app drains this
            // queue later — by which time the laundry has moved on. Judging an old
            // morning by today's availability turns a coat that was in the wash into
            // one that was never owned, or the reverse.
            sentIds = JSONArray().apply {
                for (i in 0 until closet.length())
                    closet.optJSONObject(i)?.optString("id")?.let { put(it) }
            }
            val rules = p.optJSONArray("rules")
            if (rules != null && rules.length() > 0) body.put("rules", rules)
            // What they actually reach for. Stored in the payload but never
            // forwarded, so the habits shaped the advice the user asked for by hand
            // and not the 06:45 push — the one they mostly read.
            // Only preferences for garments actually being sent: the app summarises
            // over what was still drying too, and a garment that has not dried by
            // now is not in `closet` — preferring it would ask the model for an id
            // it was never given.
            val sent = (0 until closet.length()).mapNotNull { closet.optJSONObject(it)?.optString("id") }.toSet()
            val prefers = p.optJSONArray("prefers")?.let { all ->
                JSONArray().apply {
                    for (i in 0 until all.length()) {
                        val o = all.optJSONObject(i) ?: continue
                        if (o.optString("id") in sent) put(o)
                    }
                }
            }
            if (prefers != null && prefers.length() > 0) body.put("prefers", prefers)
            // How outfits LOOKED (2026-10-07): pairs the wearer liked or voted down,
            // and their notes. Forwarded as written — the server drops any garment it
            // was not sent, so a pair naming something still drying costs nothing.
            p.optJSONObject("styleVotes")?.let { body.put("styleVotes", it) }
            // What they wore lately, as days ago counted NOW (2026-10-11): the app
            // stored times, so a snapshot written last night is still right at 06:45.
            p.optJSONObject("recentAt")?.let { at ->
                val recent = JSONObject()
                for (id in at.keys()) {
                    val d = daysAgo(at.optLong(id), System.currentTimeMillis())
                    if (d in 0..14) recent.put(id, d)
                }
                if (recent.length() > 0) body.put("recent", recent)
            }
            // What they wore, day by day (2026-11-14): the snapshot's log plus what
            // the notification queued since, bounded like the app's. Passed through:
            // the server matches the ids against the closet it is sent.
            val seen = p.optJSONArray("outfitSeen")?.let { a -> (0 until a.length()).map { a.optString(it) }.toSet() }
                ?: emptySet()
            val queue = try { JSONArray(prefs.getString(OutfitLog.KEY_QUEUE, "[]") ?: "[]") } catch (e: Exception) { JSONArray() }
            val now = System.currentTimeMillis()
            val worn = OutfitLog.overlay(p.optJSONArray("worn"), queue, seen, today(), now)
            if (worn.length() > 0) body.put("worn", worn)
            // The home climate's twelve monthly normals (season.py, 2026-11-18): the
            // server reads today's off them by date, so this snapshot never goes stale.
            p.optJSONArray("normals")?.let { if (it.length() == 12) body.put("normals", it) }
        } catch (e: Exception) {
            // A wardrobe we cannot read costs generic advice, never the notification.
        }
    }

    /** Local calendar day, the same "yyyy-MM-dd" the app compares against. */
    /**
     * "office" | "wfh" | "off" | "" — twin of dayKind() in index.html (user, 2026-10-12).
     * The app's one-day override (oa.dayKind, for TODAY only) wins; then a day off by
     * the calendar (DayOff: a public holiday or their own time-off entry, user,
     * 2026-11-26); then the office days (oa.officeDays, Date.getDay() numbers); none
     * set = "" and nothing is sent. Read only: the app owns all three keys.
     */
    private fun dayKind(prefs: android.content.SharedPreferences, calendarOff: Boolean): String {
        try {
            val o = JSONObject(prefs.getString("oa.dayKind", "") ?: "")
            val k = o.optString("kind")
            if (o.optString("day") == today() && k in setOf("office", "wfh", "off")) return k
        } catch (e: Exception) { /* no override */ }
        if (calendarOff) return "off"
        val days = try { JSONArray(prefs.getString("oa.officeDays", "[]") ?: "[]") } catch (e: Exception) { JSONArray() }
        if (days.length() == 0) return ""
        val dow = java.util.Calendar.getInstance().get(java.util.Calendar.DAY_OF_WEEK) - 1   // 0 = Sunday, as JS
        return when {
            (0 until days.length()).any { days.optInt(it, -1) == dow } -> "office"
            dow == 0 || dow == 6 -> "off"
            else -> "wfh"
        }
    }

    private fun styleFor(prefs: android.content.SharedPreferences, occasion: String): String =
        if (occasion == "office") prefs.getString("oa.styleOffice", "smart") ?: "smart"
        else prefs.getString("oa.style", "casual") ?: "casual"

    /**
     * Why recent suggestions went unworn, newest last — twin of liveSkips() in
     * index.html (user, 2026-10-16). The morning push is the request made most days,
     * so a reason given yesterday has to reach it, or tomorrow's push proposes the
     * very thing that was turned down.
     *
     * Read only: the app writes oa.skipped. A skip the notification has since
     * contradicted — a rating that day given after it, or a "Wearing it" tapped after
     * it that the app has not folded yet — is left out here; the app deletes it. With or without a
     * closet: "too formal for my day" applies to generic advice too. A corrupt log
     * costs the reasons, never the morning.
     */
    private fun recentSkips(): JSONArray = try {
        val prefs = applicationContext.getSharedPreferences("CapacitorStorage", Context.MODE_PRIVATE)
        val log = JSONArray(prefs.getString(KEY_SKIPPED, "[]") ?: "[]")
        val ratings = try { JSONArray(prefs.getString(FeedbackReceiver.KEY_LOG, "[]") ?: "[]") }
                      catch (e: Exception) { JSONArray() }
        // Notification wears the app has not folded yet. Once folded (oa.nativeSeen)
        // the app has already settled the day's skip against them, or the wearer undid
        // the wear — either way they are the app's, not evidence here.
        val seen = try { JSONArray(prefs.getString(FeedbackReceiver.KEY_NATIVE_SEEN, "[]") ?: "[]") }
                   catch (e: Exception) { JSONArray() }
        val folded = (0 until seen.length()).map { seen.optString(it) }.toSet()
        val queue = FeedbackReceiver.nativeQueue(prefs)
        val wears = (0 until queue.length()).mapNotNull { queue.optJSONObject(it) }
            .filter { it.optString("key") !in folded }.map { it.optLong("wornAt") }
        val fmt = java.text.SimpleDateFormat("yyyy-MM-dd", java.util.Locale.US)
        val live = ArrayList<String>()
        for (i in 0 until log.length()) {
            val s = log.optJSONObject(i) ?: continue
            val reason = s.optString("reason").trim().take(SKIP_MAX)
            val day = s.optString("day")
            val at = s.optLong("at")
            if (reason.isEmpty() || day.isEmpty()) continue
            // Past the window the cancelling evidence lives in, nothing is sent.
            if (System.currentTimeMillis() - at >= SKIP_DAYS * 86_400_000L) continue
            val ratedLater = (0 until ratings.length()).any { j ->
                val f = ratings.optJSONObject(j) ?: return@any false
                val fa = f.optLong("at")
                fa > at && fmt.format(java.util.Date(fa)) == day
            }
            // "Wearing it" on that day's push, tapped after the skip
            val woreLater = wears.any { it > at && fmt.format(java.util.Date(it)) == day }
            if (!ratedLater && !woreLater) live.add(reason)
        }
        JSONArray(live.takeLast(SKIP_SEND))
    } catch (e: Exception) {
        JSONArray()
    }

    private fun today(): String =
        java.text.SimpleDateFormat("yyyy-MM-dd", java.util.Locale.US)
            .format(java.util.Date())

    private fun appVersion(): String = try {
        applicationContext.packageManager
            .getPackageInfo(applicationContext.packageName, 0).versionName ?: "?"
    } catch (e: Exception) { "?" }

    companion object {
        const val DEFAULT_BASE = "http://100.112.171.54:8787"
        const val WORK_NAME = "daily-advice"
        const val UNREACHABLE_MSG =
            "Couldn't reach the advisor. Check Tailscale is connected, and Battery unrestricted in the app."
        const val WEATHER_DOWN_MSG = "The weather service is down this morning — tap to try again."
        const val SERVER_ERROR_MSG = "The advisor hit a problem this morning — tap to try again."

        /** The server's 503 for "no forecast from either provider" (app.py /advice). */
        fun isWeatherDown(code: Int, body: String?): Boolean {
            if (code != 503 || body == null) return false
            val detail = try { JSONObject(body).optString("detail", "") } catch (e: Exception) { "" }
            return detail.contains("weather", ignoreCase = true)
        }
        /** Attempts after the first. One: a bound, not a policy. */
        const val MAX_RETRIES = 1
        /** Wait before that one retry. Long enough for Tailscale to come back. */
        const val RETRY_DELAY_MS = 2 * 60 * 1000L

        /**
         * The one request both enqueuers use (AlarmReceiver, WakeActivity), so they
         * cannot drift apart on how the work is scheduled.
         *
         * Expedited so it is not parked until Doze's next maintenance window — a
         * 6am outfit delivered at 9am is worthless. On API 31+ (the minSdk) this
         * uses the expedited job quota, no foreground service, so it does not drag
         * FOREGROUND_SERVICE_DATA_SYNC into targetSdk 34.
         *
         * The backoff is what Result.retry() waits. WorkManager runs a retried
         * expedited request as an ORDINARY job, so on a phone that is Dozing and
         * not battery-exempt the retry lands at the next maintenance window rather
         * than two minutes later; with the exemption the app asks for it runs on
         * time. A late retry is still a better morning than none.
         */
        fun request(): OneTimeWorkRequest =
            OneTimeWorkRequestBuilder<AdviceWorker>()
                .setExpedited(OutOfQuotaPolicy.RUN_AS_NON_EXPEDITED_WORK_REQUEST)
                .setBackoffCriteria(BackoffPolicy.LINEAR, RETRY_DELAY_MS, TimeUnit.MILLISECONDS)
                .build()
        const val KEY_UPD_NOTIFIED = "oa.updNotified"
        /** Twin of TODAY_KEY in index.html — both sides write this one key. */
        const val KEY_TODAY = "oa.today"
        /** Twin of "oa.skipped" in index.html — the app writes it, this reads it. */
        const val KEY_SKIPPED = "oa.skipped"
        /** Twins of SKIP_SEND / SKIP_MAX in index.html; the server keeps the newest 5. */
        const val SKIP_SEND = 5
        const val SKIP_MAX = 80
        /** Twin of SKIP_DAYS in index.html — FeedbackReceiver's QUEUE_DAYS window. */
        const val SKIP_DAYS = 14
        /** Twin of PUSH_PAYLOAD_KEY in index.html — the app writes it, this reads it. */
        const val KEY_PUSH_PAYLOAD = "oa.pushPayload"
        /** Twin of "oa.closetComplete" in index.html — the tickbox, read directly. */
        const val KEY_CLOSET_COMPLETE = "oa.closetComplete"
        /** Twin of GAPS_PENDING_KEY in index.html — written here, drained there. */
        const val KEY_GAPS_PENDING = "oa.gapsPending"
        /** Days of unattended pushes to keep. */
        const val PENDING_MAX = 60
        /** Past this the payload no longer describes the wardrobe; send nothing. */
        const val PUSH_PAYLOAD_MAX_AGE_MS = 7L * 24 * 60 * 60 * 1000
        // How long to wait for WakeActivity's fix when we cannot read location
        // ourselves. Long enough for the FSI to start an activity and get a fix,
        // short enough that a device where the FSI never fires still produces the
        // fallback notification while the alarm's Doze allowance is alive.
        const val HANDOFF_GRACE_MS = 12_000L
    }
}

/**
 * In-process handoff of one GPS fix from WakeActivity to AdviceWorker.
 *
 * Deliberately NOT WorkManager input Data, and deliberately not persisted anywhere:
 * coordinates are RAM-only by locked product decision. Cleared as soon as it is read
 * so a fix cannot linger in memory after the push it was taken for.
 */
object LocationHandoff {
    @Volatile private var fix: Pair<Double, Double>? = null
    @Volatile private var takenAt: Long = 0L

    @Synchronized fun put(lat: Double, lon: Double) {
        fix = lat to lon
        takenAt = System.currentTimeMillis()
    }

    /** Returns the fix once, then forgets it. Stale fixes are discarded, not used. */
    @Synchronized fun take(): Pair<Double, Double>? {
        val f = fix
        fix = null
        if (f == null || System.currentTimeMillis() - takenAt > MAX_AGE_MS) return null
        return f
    }

    /**
     * Block until a fix arrives or the timeout expires. Used only when this process
     * cannot read location itself and must rely on WakeActivity providing one.
     * Polls rather than waits on a monitor: put() is called from the main thread and
     * the sleep here is on a Worker thread, so a coarse poll is simpler and cannot
     * deadlock.
     */
    fun await(timeoutMs: Long): Pair<Double, Double>? {
        val deadline = System.currentTimeMillis() + timeoutMs
        while (System.currentTimeMillis() < deadline) {
            take()?.let { return it }
            try { Thread.sleep(250) } catch (ie: InterruptedException) {
                Thread.currentThread().interrupt(); return null
            }
        }
        return take()
    }

    private const val MAX_AGE_MS = 10 * 60 * 1000L
}
