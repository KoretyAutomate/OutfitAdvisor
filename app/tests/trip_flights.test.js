/**
 * trip_flights.test.js — a flight in the calendar becomes the whole trip (2026-12-23).
 *
 * The user's screenshot: a flight to Tokyo Haneda sat under "Looks like a trip"
 * with It's a trip / Not a trip, and It's a trip opened a blank form. "This is too much effort. It should read the location, title, and classify
 * what the trip is already as well as how many days of changes are needed."
 *
 * Three causes, each pinned here:
 *   1. The model said Tokyo, 90% sure — but "Tokyo" also names villages in Papua
 *      New Guinea and Nepal, so the ambiguity gate sent it back to the user. The
 *      model now names the country, and "Tokyo, Japan" is tried first.
 *   2. The flight entry covers the FLIGHT (departure day to arrival day). The
 *      return lands the same day it leaves, spans no night and was never read —
 *      packing was sized for 2 days instead of 3. The return leg is now paired with the outbound.
 *   3. When it still has to ask, the sheet opens on the model's answer — city,
 *      kind of trip — not on a blank form; and the number of days can be changed.
 *
 * Run: npm test   (or: node tests/trip_flights.test.js)
 */
const fs = require("fs");
const path = require("path");
const { JSDOM } = require("jsdom");

const HTML = path.join(__dirname, "..", "www", "index.html");
let passed = 0, failed = 0;
const check = (name, cond, detail = "") => {
  if (cond) { passed++; console.log(`[PASS] ${name}`); }
  else { failed++; console.log(`[FAIL] ${name}  ${JSON.stringify(detail)}`); }
};

const dom = new JSDOM(fs.readFileSync(HTML, "utf8"), {
  runScripts: "dangerously", url: "https://localhost/", pretendToBeVisual: true,
});
const w = dom.window;
const doc = w.document;
const ev = (c) => w.eval(c);
const drain = async (n = 8) => { for (let i = 0; i < n; i++) await new Promise(r => setTimeout(r, 0)); };

const HOME = '{label:"Princeton, New Jersey, 08540",postal:"08540",lat:40.4,lon:-74.7}';
// Open-Meteo's real answer to name=Tokyo, captured 2026-12-23 and trimmed.
const TOKYO = {"results": [{"name": "Tokyo", "latitude": 35.6895, "longitude": 139.69171, "country": "Japan", "country_code": "JP", "admin1": "Tokyo", "timezone": "Asia/Tokyo"}, {"name": "Tokyo", "latitude": -8.4, "longitude": 147.15, "country": "Papua New Guinea", "country_code": "PG", "admin1": "Central Province", "timezone": "Pacific/Port_Moresby"}, {"name": "Tokyo", "latitude": 29.16998, "longitude": 83.16319, "country": "Nepal", "country_code": "NP", "admin1": "Karnali Pradesh", "admin2": "Dolpa", "timezone": "Asia/Kathmandu"}, {"name": "Tōkyō Zan", "latitude": 37.94393, "longitude": 138.47507, "country": "Japan", "country_code": "JP", "admin1": "Niigata", "admin2": "Sado", "timezone": "Asia/Tokyo"}, {"name": "Tokyo Hill", "latitude": 26.92061, "longitude": -97.86361, "country": "United States", "country_code": "US", "admin1": "Texas", "admin2": "Kenedy", "timezone": "America/Chicago"}, {"name": "Tonggŏch’ado-ri", "latitude": 34.23806, "longitude": 125.93944, "country": "South Korea", "country_code": "KR", "admin1": "Jeollanam-do", "admin2": "Jindo-gun", "timezone": "Asia/Seoul"}, {"name": "Tokyo Heliport", "latitude": 35.63333, "longitude": 139.85, "country": "Japan", "country_code": "JP", "admin1": "Chiba", "admin2": "Urayasu-shi", "timezone": "Asia/Tokyo"}, {"name": "Tokyo Disney Land", "latitude": 35.63308, "longitude": 139.88057, "country": "Japan", "country_code": "JP", "admin1": "Chiba", "admin2": "Urayasu-shi", "timezone": "Asia/Tokyo"}, {"name": "Country Farm German Village", "latitude": 35.40516, "longitude": 140.06017, "country": "Japan", "country_code": "JP", "admin1": "Chiba", "admin2": "Sodegaura-shi", "timezone": "Asia/Tokyo"}, {"name": "Tōkyōkō Yachō Kōen", "latitude": 35.58362, "longitude": 139.76283, "country": "Japan", "country_code": "JP", "admin1": "Tokyo", "admin2": "Ōta-ku", "timezone": "Asia/Tokyo"}, {"name": "Tokyo Disney Resort", "latitude": 35.63285, "longitude": 139.88129, "country": "Japan", "country_code": "JP", "admin1": "Chiba", "admin2": "Urayasu-shi", "timezone": "Asia/Tokyo"}, {"name": "Tokyo International Airport", "latitude": 35.55226, "longitude": 139.7797, "country": "Japan", "country_code": "JP", "admin1": "Tokyo", "admin2": "Ōta-ku", "timezone": "Asia/Tokyo"}, {"name": "Tōkyō Rinkai Kōiki Bōsai Kōen", "latitude": 35.63538, "longitude": 139.79436, "country": "Japan", "country_code": "JP", "admin1": "Tokyo", "admin2": "Koto-ku", "timezone": "Asia/Tokyo"}]};

// An outbound and a return shaped like the real ones (fictional flights, a week
// from now), in phone time: out 09:45 → 00:20 next day, back 02:25 → 15:15 same day.
const H = 3600000, DAY = 24 * H;
const DAY0 = (() => { const d = new Date(Date.now() + 7 * DAY); d.setHours(0, 0, 0, 0); return d.getTime(); })();
const OUT = { id: "xx100", calendarId: "c1", isAllDay: false,
  title: "Sky Air XX100: New York (JFK) → Tokyo Haneda (HND)",
  location: "John F. Kennedy International Airport (JFK), Terminal 4",
  startDate: DAY0 + 9.75 * H, endDate: DAY0 + DAY + 20 / 60 * H };
const BACK = { id: "xx101", calendarId: "c1", isAllDay: false,
  title: "Sky Air XX101: Tokyo Haneda (HND) → New York (JFK)",
  location: "Tokyo Haneda Airport (HND), Terminal 3",
  startDate: DAY0 + 2 * DAY + 2.4167 * H, endDate: DAY0 + 2 * DAY + 15.25 * H };
const isoOf = (ms) => { const d = new Date(ms);
  return `${d.getFullYear()}-${String(d.getMonth()+1).padStart(2,"0")}-${String(d.getDate()).padStart(2,"0")}`; };

/** The device: one calendar holding the given events; the server's triage answer;
    Open-Meteo answering from the captured fixture. */
const NYC = { results: [{ name: "New York", latitude: 40.71427, longitude: -74.00597,
  country: "United States", country_code: "US", admin1: "New York", timezone: "America/New_York" }] };
// Only Cambridge, Massachusetts — as if the geocoder had dropped the English one.
const CAMBRIDGE_US = { results: [{ name: "Cambridge", latitude: 42.3751, longitude: -71.10561,
  country: "United States", country_code: "US", admin1: "Massachusetts", timezone: "America/New_York" }] };
const GEO = { "Tokyo": TOKYO, "New York": NYC, "Cambridge": CAMBRIDGE_US };

/** triage: an answer, or a JS function source taking the request body. */
function device(events, triage) {
  const answer = typeof triage === "string" ? triage : `() => (${JSON.stringify(triage)})`;
  ev(`
    readAllowedEvents = globalThis.__realReadAllowed;
    triageCandidate = globalThis.__realTriage;
    Plugins.OutfitAlarm = Object.assign(Plugins.OutfitAlarm || {}, { listCalendars: async () => ({calendars:[
      {id:"c1", title:"Personal", account:"me@example.com", shared:false}]}) });
    Plugins.CapacitorCalendar = {
      checkPermission: async () => ({result:"granted"}),
      listEventsInRange: async () => ({result: ${JSON.stringify(events)} }),
    };
    calMode = "all"; calSel = []; home = ${HOME};
    trips = []; tripsDismissed = []; tripsRejected = []; candidates = []; places = [];
    globalThis.__triaged = []; globalThis.__geoAsked = [];
    fetch = async (url, opts) => {
      url = String(url);
      if (url.includes("/triage")) {
        const body = JSON.parse(opts.body);
        globalThis.__triaged.push(body);
        return { ok: true, json: async () => (${answer})(body) };
      }
      if (url.includes("geocoding-api.open-meteo.com")) {
        const name = new URL(url).searchParams.get("name");
        globalThis.__geoAsked.push(name);
        return { ok: true, json: async () => (${JSON.stringify(GEO)}[name] || {}) };
      }
      throw new Error("unexpected fetch: " + url);
    };
  `);
}

const TRIAGE = { isTrip: true, city: "Tokyo", country: "Japan", type: "business",
                 confidence: 0.9, reason: "International flight to Tokyo" };

(async () => {
  await ev("appReady");
  ev("globalThis.__realReadAllowed = readAllowedEvents; globalThis.__realTriage = triageCandidate;");

  console.log("\n--- 1. pairing an outbound flight with its return ---------------");
  check("an outbound and its return are one trip there and back",
    ev(`isReturnLeg(${JSON.stringify(OUT)}, ${JSON.stringify(BACK)})`) === true);
  check("the same route flown again in the SAME direction is not a return",
    ev(`isReturnLeg(${JSON.stringify(OUT)}, ${JSON.stringify({ ...OUT, id: "x" })})`) === false);
  check("one shared code is not enough (a connection onward from Haneda)",
    ev(`isReturnLeg(${JSON.stringify(OUT)}, {title:"ANA NH15: Tokyo (HND) → Osaka (ITM)",location:""})`) === false);
  check("entries with no codes never pair",
    ev(`isReturnLeg({title:"Trip to Tokyo"}, {title:"Back from Tokyo"})`) === false);

  check("an airline written as letters is not an airport (ANA … JFK → HND)",
    ev(`isReturnLeg({title:"ANA NH109: JFK → HND"}, {title:"ANA NH110: HND → JFK"})`) === true &&
    ev(`JSON.stringify(legRoute({title:"JAL JL5: JFK -> HND"}))`) === '{"from":"JFK","to":"HND"}');
  check("bracketed codes with no arrow still make a route",
    ev(`JSON.stringify(legRoute({title:"Newark (EWR) to Tokyo Haneda (HND)"}))`) === '{"from":"EWR","to":"HND"}');
  check("a title that is not a route has none",
    ev(`legRoute({title:"Offsite with BOS OFF and NYC team"})`) === null);

  const NEXT = { ...OUT, id: "xx100b", startDate: OUT.startDate + 20 * DAY, endDate: OUT.endDate + 20 * DAY };
  const NEXTBACK = { ...BACK, id: "xx101b", startDate: BACK.startDate + 20 * DAY, endDate: BACK.endDate + 20 * DAY };
  const all = JSON.stringify([NEXTBACK, BACK, NEXT, OUT].sort((a, b) => a.startDate - b.startDate));
  check("each outbound finds its OWN return, the nearer one",
    ev(`findReturnLeg(${JSON.stringify(OUT)}, ${all}, new Set()).id`) === "xx101" &&
    ev(`findReturnLeg(${JSON.stringify(NEXT)}, ${all}, new Set()).id`) === "xx101b");
  check("a return already used by a settled trip is not offered again — nor the next trip's",
    ev(`findReturnLeg(${JSON.stringify(OUT)}, ${all}, new Set(["xx101"]))`) === null);
  // Two trips on the same route 12 days apart; the first's return was never entered.
  const SOON = { ...OUT, id: "xx100s", startDate: OUT.startDate + 12 * DAY, endDate: OUT.endDate + 12 * DAY };
  const SOONBACK = { ...BACK, id: "xx101s", startDate: BACK.startDate + 12 * DAY, endDate: BACK.endDate + 12 * DAY };
  check("the search stops at the next departure on the same route",
    ev(`findReturnLeg(${JSON.stringify(OUT)}, ${JSON.stringify([OUT, SOON, SOONBACK])}, new Set())`) === null &&
    ev(`findReturnLeg(${JSON.stringify(SOON)}, ${JSON.stringify([OUT, SOON, SOONBACK])}, new Set()).id`) === "xx101s");
  check("a 'return' more than TRIP_LEG_DAYS later is not paired",
    ev(`findReturnLeg(${JSON.stringify(OUT)}, ${JSON.stringify([OUT, { ...BACK, startDate: OUT.endDate + 31 * DAY, endDate: OUT.endDate + 31 * DAY + H }])}, new Set())`) === null);
  check("nor one that would make the trip longer than 30 nights",
    ev(`findReturnLeg(${JSON.stringify(OUT)}, ${JSON.stringify([OUT, { ...BACK, startDate: OUT.endDate + 29.9 * DAY, endDate: OUT.endDate + 30.5 * DAY }])}, new Set())`) === null);

  check("toCandidate runs the trip until the return lands",
    ev(`toCandidate(${JSON.stringify(OUT)}, ${JSON.stringify(BACK)}).end`) === isoOf(BACK.endDate) &&
    ev(`toCandidate(${JSON.stringify(OUT)}, ${JSON.stringify(BACK)}).nights`) === 2);
  check("without one it is the flight alone, as before",
    ev(`toCandidate(${JSON.stringify(OUT)}).nights`) === 1);

  console.log("\n--- 2. a Tokyo flight now adds itself, at its full length ------");
  device([OUT, BACK], TRIAGE);
  let d = await ev("scanCalendar()");
  check("THE POINT: the Tokyo flight becomes a trip without a question",
    d.added === 1 && d.asked === 0 && ev("candidates.length") === 0, d);
  const t = ev("trips[0]") || {};
  check("to Tokyo, JAPAN — not the namesake in Papua New Guinea or Nepal",
    /^Tokyo, .*JP$/.test(t.place || "") && Math.abs(t.lat - 35.69) < 0.1, t.place);
  check("from the outbound's departure to the return's landing: 3 days of clothes",
    t.start === isoOf(OUT.startDate) && t.end === isoOf(BACK.endDate) &&
    ev(`nightsBetween(trips[0].start, trips[0].end)`) + 1 === 3, [t.start, t.end]);
  check("classified as the model said: business, smart and casual",
    t.type === "business" && JSON.stringify(t.styles) === '["smart","casual"]', t);
  check("the return flight was not judged as a trip of its own",
    ev("globalThis.__triaged.length") === 1, ev("globalThis.__triaged.length"));
  check("the return's text never left the phone",
    !JSON.stringify(ev("globalThis.__triaged")).includes("XX101"), ev("globalThis.__triaged"));
  check("the geocoder saw only the city name — never the airport or the hotel",
    ev("globalThis.__geoAsked").every(n => n === "Tokyo"), ev("globalThis.__geoAsked"));
  d = await ev("scanCalendar()");
  check("a second scan adds nothing more", d.added === 0 && ev("trips.length") === 1, d);

  console.log("\n--- 3. without a country it still asks — the old safety holds ----");
  device([OUT, BACK], { ...TRIAGE, country: null });
  d = await ev("scanCalendar()");
  check("bare 'Tokyo' names several far-apart places, so it asks",
    d.added === 0 && d.asked === 1, d);
  const c = ev("candidates[0]") || {};
  check("…but the question carries the model's answer",
    c.guess && c.guess.city === "Tokyo" && c.guess.type === "business", c.guess);
  check("…and the reason it is asking", /different places/.test(c.why || ""), c.why);
  check("the card shows the guess, the length and the reason",
    /Tokyo · business · 3 days/.test(doc.getElementById("candList").textContent) &&
    /asking because/.test(doc.getElementById("candList").textContent),
    doc.getElementById("candList").textContent);

  console.log("\n--- 4. It's a trip → opens on the answer, not a blank form -------");
  device([OUT, BACK], { ...TRIAGE, country: "Japan", confidence: 0.4 });
  d = await ev("scanCalendar()");
  check("an unsure model still asks", d.asked === 1 && d.added === 0, d);
  check("and its guess is 'Tokyo, Japan'", ev("candidates[0].guess.city") === "Tokyo, Japan", ev("candidates[0]"));
  doc.querySelector("#candList [data-conf]").click();
  await drain(20);
  check("the sheet's city box is already filled in", doc.getElementById("tsCity").value === "Tokyo, Japan",
    doc.getElementById("tsCity").value);
  check("the kind of trip is already chosen",
    doc.querySelector('#tsType [data-t="business"]').classList.contains("on") &&
    doc.querySelector('#tsStyles [data-s="smart"]').classList.contains("on"));
  const first = doc.querySelector("#tsMatches [data-pick]");
  check("Tokyo, Japan is the first match offered", !!first && /Tokyo, Tokyo, Japan/.test(first.textContent),
    first && first.textContent);
  check("the sheet counts the whole trip: 3 days",
    doc.getElementById("tsNDays").textContent === "3" && /3 days/.test(doc.getElementById("tsWhen").textContent),
    doc.getElementById("tsWhen").textContent);

  console.log("\n--- 5. days of clothes can be changed --------------------------");
  doc.getElementById("tsDayPlus").click(); doc.getElementById("tsDayPlus").click();
  check("+ adds a day to the end", ev("tsheet.trip.end") === isoOf(BACK.endDate + 2 * DAY) &&
    doc.getElementById("tsNDays").textContent === "5", ev("tsheet.trip.end"));
  for (let i = 0; i < 10; i++) doc.getElementById("tsDayMinus").click();
  check("− stops at one day, never before departure",
    ev("tsheet.trip.end") === ev("tsheet.trip.start") && doc.getElementById("tsNDays").textContent === "1",
    [ev("tsheet.trip.start"), ev("tsheet.trip.end")]);
  for (let i = 0; i < 40; i++) doc.getElementById("tsDayPlus").click();
  check("+ stops at 30 days, the most the server will pack for",
    doc.getElementById("tsNDays").textContent === "30", doc.getElementById("tsNDays").textContent);
  check("isoAdd crosses a month and a year by the calendar",
    ev('isoAdd("2026-12-31",1)') === "2027-01-01" && ev('isoAdd("2027-03-01",-1)') === "2027-02-28");
  check("and the clocks going back does not lose a day",
    ev('isoAdd("2026-11-01",1)') === "2026-11-02");

  console.log("\n--- 6. the country qualifier is normalised ---------------------");
  check("USA and UK become the geocoder's names",
    ev('geoCountryName("USA")') === "United States" && ev('geoCountryName("uk")') === "United Kingdom");
  check("a comma cannot smuggle in a second qualifier",
    !ev('geoCountryName("Japan, Osaka")').includes(","), ev('geoCountryName("Japan, Osaka")'));
  check("nothing that is not a name", ev('geoCountryName("12")') === "" && ev("geoCountryName(null)") === "");

  console.log("\n--- 7. pre-push review findings, end to end -----------------------");
  // Whichever way the entry flies, the model names where it LANDS.
  const byTitle = `(b) => /→ New York/.test(b.title)
    ? {isTrip:true, city:"New York", country:"United States", type:"vacation", confidence:.9, reason:"home"}
    : ${JSON.stringify(TRIAGE)}`;
  // A return whose outbound is older than the look-back, then the next trip.
  // 13 days ago: inside the look-back, and close enough to the next departure to pair
  // with it on text alone (the reviewer's case was 25 days back, departure tomorrow).
  const ORPHAN = { ...BACK, id: "old-back", startDate: DAY0 - 20 * DAY, endDate: DAY0 - 20 * DAY + 13 * H };
  device([ORPHAN, OUT, BACK], byTitle);
  ev(`Plugins.CapacitorCalendar.listEventsInRange = async () => ({result: ${JSON.stringify([ORPHAN, OUT, BACK])}});`);
  d = await ev("scanCalendar()");
  const c7 = ev("candidates[0]") || {};
  check("an orphaned return does not swallow the next departure: it is asked about, whole",
    d.added === 0 && d.asked === 1 && c7.calId === "xx100" && c7.end === isoOf(BACK.endDate), { d, c7 });
  check("…with the reason, and the model's answer ready on the card",
    /other way/.test(c7.why || "") && c7.guess.city === "Tokyo" && c7.guess.type === "business", c7);
  check("…and the flight already flown makes no card of its own",
    !ev("candidates").some(c => c.calId === "old-back") &&
    !ev("globalThis.__triaged").some(b => /→ New York/.test(b.title)), ev("globalThis.__triaged"));
  check("the asked trip's return is not shown as a second card",
    !ev("candidates").some(c => c.calId === "xx101"), ev("candidates").map(c => c.calId));

  // Back-to-back trips: once the earlier trip is SAVED (as a scan before it left
  // does), its return is a known return, and the next departure adds itself.
  const PREV_OUT = { ...OUT, id: "prev-out", startDate: DAY0 - 25 * DAY, endDate: DAY0 - 24 * DAY };
  const PREV_BACK = { ...ORPHAN, id: "prev-back" };
  device([PREV_OUT, PREV_BACK, OUT, BACK], byTitle);
  ev(`trips = [{id:"prev",calId:"prev-out",returnId:"prev-back",title:"t",start:"${isoOf(PREV_OUT.startDate)}",
       end:"${isoOf(PREV_BACK.endDate)}",lat:35.7,lon:139.7,place:"Tokyo",type:"business",styles:["smart"],
       notifyDays:2,packed:[]}];`);
  d = await ev("scanCalendar()");
  check("back-to-back trips: with the earlier one saved, the next adds itself",
    d.added === 1 && ev("trips").some(t => t.calId === "xx100" && t.end === isoOf(BACK.endDate)), d);
  device([PREV_OUT, PREV_BACK, OUT, BACK], byTitle);
  d = await ev("scanCalendar()");
  check("…unsaved, the history proves nothing, so it is asked about — not lost",
    d.added === 0 && ev("candidates").some(c => c.calId === "xx100"), [d, ev("candidates").map(c => c.calId)]);

  // The reviewer's alternating run, from a home far from the airport: out, back,
  // out, back(home), out, back. Nothing may be invented and the trip ahead not lost.
  const RUN = [-35, -25, -5, 2, 7, 9].map((off, i) => ({ ...(i % 2 ? BACK : OUT), id: "run" + i,
    startDate: DAY0 - 7 * DAY + off * DAY + 10 * H, endDate: DAY0 - 7 * DAY + off * DAY + (i % 2 ? 23 : 34) * H }));
  device(RUN, byTitle);
  ev(`home = {label:"Albany, New York",postal:"",lat:42.7,lon:-73.8};`);
  d = await ev("scanCalendar()");
  check("an alternating run invents no trip to the home airport",
    !ev("trips").some(t => /New York/.test(t.place || "")), ev("trips"));
  check("…and the trip ahead (+7) is not lost: added or asked about",
    ev("trips").some(t => t.calId === "run4") || ev("candidates").some(c => c.calId === "run4"),
    [ev("trips").map(t => t.calId), ev("candidates").map(c => c.calId)]);

  // A flight already saved as a trip of its own is not another trip's return.
  device([OUT, BACK], TRIAGE);
  ev(`trips = [{id:"own",calId:"xx101",title:"t",start:"${isoOf(BACK.startDate)}",end:"${isoOf(BACK.endDate)}",
       lat:35.7,lon:139.7,place:"Tokyo",type:"vacation",styles:["casual"],notifyDays:2,packed:[]}];`);
  d = await ev("scanCalendar()");
  check("a saved trip's own departure is never claimed as a return",
    ev("trips").filter(t => t.calId === "xx101" || t.returnId === "xx101").length === 1, ev("trips"));

  // A trip under way, never scanned before it left: out in the past, home ahead.
  const AWAY_OUT = { ...OUT, id: "away-out", startDate: DAY0 - 10 * DAY, endDate: DAY0 - 9 * DAY };
  const HOME_AGAIN = { ...BACK, id: "home-again", startDate: DAY0 - 2 * DAY, endDate: DAY0 - 2 * DAY + 13 * H };
  device([AWAY_OUT, HOME_AGAIN, OUT, BACK], byTitle);
  // Albany: 210 km from New York, so a flight home there passes the distance test.
  ev(`home = {label:"Albany, New York",postal:"",lat:42.7,lon:-73.8};`);
  d = await ev("scanCalendar()");
  check("from a home far from the airport, a flight home is never added as a trip",
    !ev("trips").some(t => /New York/.test(t.place || "")), ev("trips"));
  check("…it is asked about instead",
    ev("candidates").some(c => c.calId === "home-again"), ev("candidates").map(c => c.calId));
  check("…and the next trip out is not held back by it: Tokyo is there, whole (asked — no saved anchor)",
    ev("candidates").some(c => c.calId === "xx100" && c.end === isoOf(BACK.endDate)), ev("candidates"));
  check("a flight that may be somebody's way home is never remembered as dismissed",
    !ev("tripsDismissed").includes("xx101"), ev("tripsDismissed"));

  device([OUT], { ...TRIAGE, city: "Cambridge", country: "United Kingdom" });
  d = await ev("scanCalendar()");
  check("a stated country is never dropped: Cambridge, UK is not placed in Massachusetts",
    d.added === 0 && d.asked === 1, { d, trips: ev("trips") });
  check("…and the geocoder was asked only with the country attached",
    ev("globalThis.__geoAsked").length === 1, ev("globalThis.__geoAsked"));

  device([OUT], { ...TRIAGE, country: null });
  const LONG = { ...BACK, startDate: OUT.endDate + 29.9 * DAY, endDate: OUT.endDate + 30.5 * DAY };
  ev("readAllowedEvents = async () => " + JSON.stringify([OUT, LONG]) + ";");
  ev("triageCandidate = async () => ({decision:'ask', why:'x', guess:{}});");
  d = await ev("scanCalendar()");
  check("an over-long pair leaves the outbound as its own candidate, as before",
    ev("(candidates.find(c=>c.calId==='xx100')||{}).nights") === 1,
    ev("candidates"));

  console.log("\n--- 8. the user's 'Not a trip' holds over pairing --------------");
  device([OUT, BACK], TRIAGE);
  ev(`tripsDismissed = ["xx101"]; tripsRejected = ["xx101"];`);
  d = await ev("scanCalendar()");
  check("a return the user dismissed does not stretch the outbound",
    d.added === 1 && ev("trips[0].end") === isoOf(OUT.endDate), [d, ev("trips[0]")]);

  // The outbound is asked about (the model was unsure); its return, judged alone
  // as a flight HOME, is skipped — but must not join the dismissed list, or the
  // trip would lose its return for good once the user says "It's a trip".
  const unsure = `(b) => /→ New York/.test(b.title)
    ? {isTrip:true, city:"New York", country:"United States", type:"vacation", confidence:.9, reason:"home"}
    : ${JSON.stringify({ ...TRIAGE, confidence: 0.4 })}`;
  const LATER = { ...OUT, id: "xx100L", startDate: OUT.startDate + 9 * DAY, endDate: OUT.endDate + 9 * DAY };
  device([OUT, BACK, LATER], unsure);
  d = await ev("scanCalendar()");
  check("the open trip's return, skipped as a flight home, is not remembered as dismissed",
    !ev("tripsDismissed").includes("xx101"), [d, ev("tripsDismissed")]);
  ev(`trips.push({id:"trp-x",calId:"xx100",title:"t",start:"${isoOf(OUT.startDate)}",end:"${isoOf(OUT.endDate)}",
       lat:35.7,lon:139.7,place:"Tokyo",type:"business",styles:["smart"],notifyDays:2,packed:[]});`);
  check("so once the user confirms the outbound, its return is still there to pair",
    ev(`findReturnLeg(${JSON.stringify(OUT)}, ${JSON.stringify([OUT, BACK, LATER])}, new Set()).id`) === "xx101");

  console.log("\n--- 9. a finished trip's return stays its own ------------------");
  device([OUT, BACK], TRIAGE);
  d = await ev("scanCalendar()");
  check("an added trip remembers its return flight", ev("trips[0].returnId") === "xx101", ev("trips[0]"));
  // Later on: the outbound has dropped out of what the scan reads, its return
  // (6 days ago) has not, and another departure is a week out — close enough to
  // pair with that return on text alone.
  const SHIFT = -15 * DAY;
  const PAST_BACK = { ...BACK, startDate: BACK.startDate + SHIFT, endDate: BACK.endDate + SHIFT };
  const NEW_OUT = { ...OUT, id: "xx100n" };
  const saved = ev("JSON.stringify(trips)");
  device([PAST_BACK, NEW_OUT], (b) => b);
  ev(`trips = ${saved};`);
  ev(`Plugins.CapacitorCalendar.listEventsInRange = async () => ({result: ${JSON.stringify([PAST_BACK, NEW_OUT])}});`);
  ev(`triageCandidate = async (c) => (globalThis.__triaged.push(c), {decision:"ask", why:"x", guess:{}});`);
  d = await ev("scanCalendar()");
  check("…so it cannot pair with — and swallow — the next departure",
    !ev("globalThis.__triaged").some(c => c.calId === "xx101") &&
    ev("globalThis.__triaged").some(c => c.calId === "xx100n"), ev("globalThis.__triaged"));
  check("a trip confirmed by hand remembers it too",
    ev(`(()=>{candidates=[{calId:"z1",title:"t",start:"${isoOf(OUT.startDate)}",end:"${isoOf(BACK.endDate)}",
      nights:2,hint:"",returnId:"zr",guess:{}}]; renderTrips();
      document.querySelector('#candList [data-conf]').click(); return tsheet&&tsheet.trip.returnId;})()`) === "zr");
  ev("closeTripSheet()");

  // The saved trip's outbound has dropped out of what is read; its return has not.
  // That return is explained by the trip it is saved on, so the next departure is
  // plainly a new trip and adds itself rather than being asked about.
  device([PAST_BACK, NEW_OUT, { ...BACK, id: "xx101n" }], TRIAGE);
  ev(`trips = ${saved};`);
  d = await ev("scanCalendar()");
  check("a saved trip's return counts as explained: the next departure adds itself",
    d.added === 1 && ev("trips").some(t => t.calId === "xx100n"), [d, ev("candidates").map(c => [c.calId, c.why])]);

  console.log("\n--- 11. a return rides with its trip, and is never dismissed ------");
  const LATER2 = { ...OUT, id: "later2", startDate: BACK.startDate + 6 * DAY, endDate: BACK.endDate + 7 * DAY };
  device([OUT, BACK, LATER2], unsure);
  d = await ev("scanCalendar()");
  check("an asked trip's return is not judged on its own",
    !ev("globalThis.__triaged").some(b => b.title === BACK.title), ev("globalThis.__triaged").map(b => b.title));
  const ORPHAN2 = { ...BACK, id: "old-back2", startDate: DAY0 - 20 * DAY, endDate: DAY0 - 20 * DAY + 13 * H };
  device([ORPHAN2, OUT, BACK, LATER2], byTitle);
  d = await ev("scanCalendar()");
  check("a return judged alone as 'a trip home' is skipped but not remembered as dismissed",
    ev("globalThis.__triaged").some(b => b.title === BACK.title) && !ev("tripsDismissed").includes("xx101"),
    [ev("globalThis.__triaged").map(b => b.title), ev("tripsDismissed")]);

  console.log("\n--- 12. second-round review: unclear direction, stale returns -----");
  // Home unset: every entry is asked. A flight home must still not hold back the
  // next departure as its "return".
  device([AWAY_OUT, HOME_AGAIN, OUT, BACK], byTitle);
  ev("home = null;");
  d = await ev("scanCalendar()");
  check("asked for another reason, a flight home still holds nothing back",
    ev("candidates").some(c => c.calId === "xx100"), ev("candidates").map(c => c.calId));

  // A candidate whose proposed return has since become a trip of its own.
  device([OUT, BACK], TRIAGE);
  ev(`trips = [{id:"other",calId:"xx101",title:"t",start:"${isoOf(BACK.startDate)}",end:"${isoOf(BACK.endDate)}",
       lat:40.7,lon:-74,place:"New York",type:"vacation",styles:["casual"],notifyDays:2,packed:[]}];
     candidates = [toCandidate(${JSON.stringify(OUT)}, ${JSON.stringify(BACK)})]; renderTrips();`);
  doc.querySelector("#candList [data-conf]").click();
  await drain(20);
  check("a return another trip has claimed is dropped when the sheet opens",
    !ev("tsheet.trip.returnId") && ev("tsheet.trip.end") === isoOf(OUT.endDate),
    [ev("tsheet.trip.returnId"), ev("tsheet.trip.end")]);
  ev(`tsheet.trip.lat=35.7; tsheet.trip.lon=139.7; tsheet.trip.place="Tokyo"; tsheet.trip.returnId="xx101";`);
  doc.getElementById("tsSave").click();
  await drain(20);
  check("…and again at the moment of saving: one flight is never two trips' legs",
    ev("trips").filter(t => t.calId === "xx101" || t.returnId === "xx101").length === 1, ev("trips"));
  ev("closeTripSheet(); document.getElementById('packWrap').classList.remove('show');");

  console.log("\n--- 13. third-round review: stale lookups, late returns ----------");
  // The return reaches the calendar after the trip was added on its own.
  device([OUT], TRIAGE);
  d = await ev("scanCalendar()");
  check("before the return exists, the trip is the flight alone", ev("trips[0].end") === isoOf(OUT.endDate), ev("trips[0]"));
  ev(`Plugins.CapacitorCalendar.listEventsInRange = async () => ({result: ${JSON.stringify([OUT, BACK])}});`);
  d = await ev("scanCalendar()");
  check("when the return appears, the untouched automatic trip takes it, dates and all",
    ev("trips[0].end") === isoOf(BACK.endDate) && ev("trips[0].returnId") === "xx101", ev("trips[0]"));
  device([OUT], TRIAGE);
  d = await ev("scanCalendar()");
  ev("delete trips[0].auto;");                       // saved by hand: the user's now
  ev(`Plugins.CapacitorCalendar.listEventsInRange = async () => ({result: ${JSON.stringify([OUT, BACK])}});`);
  d = await ev("scanCalendar()");
  check("one the user saved by hand keeps the dates they chose (its return is recorded)",
    ev("trips[0].end") === isoOf(OUT.endDate) && ev("trips[0].returnId") === "xx101", ev("trips[0]"));

  // A saved trip already paired; then an unrelated EWR→HND and an overnight HND→JFK.
  const EWR_OUT = { ...OUT, id: "ewr-out", title: "Sky Air XX200: Newark (EWR) → Tokyo Haneda (HND)",
    startDate: OUT.startDate + 5 * DAY, endDate: OUT.endDate + 5 * DAY };
  const NIGHT_BACK = { ...BACK, id: "night-back", startDate: BACK.startDate + 6 * DAY, endDate: BACK.startDate + 7 * DAY };
  device([OUT, BACK, EWR_OUT, NIGHT_BACK], TRIAGE);
  ev(`trips = [{id:"p",calId:"xx100",returnId:"xx101",title:"t",start:"${isoOf(OUT.startDate)}",end:"${isoOf(BACK.endDate)}",
       lat:35.7,lon:139.7,place:"Tokyo",type:"business",styles:["smart"],notifyDays:2,packed:[]}];`);
  d = await ev("scanCalendar()");
  check("a trip that has its return claims no other flight",
    ev("globalThis.__triaged").some(b => b.title === NIGHT_BACK.title), ev("globalThis.__triaged").map(b => b.title));

  // The automatic lookup must not land under text the user has since typed.
  ev(`trips=[]; openTripSheet({id:"s1",calId:"s1",title:"t",start:"${isoOf(OUT.startDate)}",end:"${isoOf(BACK.endDate)}",
       type:"vacation",styles:["casual"],notifyDays:2,laundryBefore:false,packed:[]},true,"");
     document.getElementById("tsCity").value="New York";
     fetch = async () => { await new Promise(r=>setTimeout(r,30)); return { ok:true, json: async () => (${JSON.stringify(NYC)}) }; };`);
  const pending = ev("findCity()");
  doc.getElementById("tsCity").value = "London";
  await pending; await drain(10);
  check("a lookup the user typed over is discarded, not picked under the new name",
    ev("tsheet.trip.lat") == null && ev("tsheet.geo") == null, [ev("tsheet.trip.place"), ev("tsheet.geo")]);
  ev("closeTripSheet();");

  console.log("\n--- 14. the user's no vs the scan's own skips ---------------------");
  // Upgrading from 1.66: its scan skipped this return as "a trip to home" and
  // stored that in tripsDismissed. It is not the user's decision.
  device([OUT, BACK], TRIAGE);
  ev(`tripsDismissed = ["xx101"];`);
  d = await ev("scanCalendar()");
  check("a 1.66 automatic skip does not stop a trip finding its return",
    d.added === 1 && ev("trips[0].end") === isoOf(BACK.endDate), ev("trips[0]"));
  // A cancelled duplicate departure the user marked "Not a trip".
  const DUP = { ...OUT, id: "dup", startDate: OUT.startDate + 1 * H, endDate: OUT.endDate + 1 * H };
  device([OUT, DUP, BACK], TRIAGE);
  ev(`tripsDismissed = ["dup"]; tripsRejected = ["dup"];`);
  d = await ev("scanCalendar()");
  check("a departure the user rejected does not stop the search for the return",
    ev("trips").some(t => t.calId === "xx100" && t.end === isoOf(BACK.endDate)), ev("trips"));
  // "Not a trip" on the card records the user's own no.
  device([OUT], { ...TRIAGE, confidence: 0.3 });
  d = await ev("scanCalendar()");
  doc.querySelector("#candList [data-dis]").click(); await drain(10);
  check("'Not a trip' is remembered as the user's rejection",
    ev("tripsRejected").includes("xx100") && ev("tripsDismissed").includes("xx100"), ev("tripsRejected"));

  console.log("\n--- 15. the user's no is honoured everywhere ----------------------");
  // Both shown (direction unclear, home unset): the user rejects the return card.
  device([OUT, BACK], TRIAGE);
  ev(`home = null; candidates = [toCandidate(${JSON.stringify(OUT)}, ${JSON.stringify(BACK)}),
       toCandidate(${JSON.stringify(BACK)}, {...${JSON.stringify(BACK)}, id:"x", endDate:${BACK.endDate + 2 * DAY}})];
     renderTrips();`);
  doc.querySelector('#candList [data-dis="xx101"]').click(); await drain(10);
  check("rejecting the proposed return shortens the outbound's card back to its own flight",
    ev("candidates[0].end") === isoOf(OUT.endDate) && !ev("candidates[0].returnId"), ev("candidates[0]"));
  ev(`candidates[0].returnId = "xx101"; candidates[0].soloEnd = "${isoOf(OUT.endDate)}"; renderTrips();`);
  doc.querySelector('#candList [data-conf="xx100"]').click(); await drain(20);
  check("…and confirming the outbound never adopts the rejected flight",
    !ev("tsheet.trip.returnId") && ev("tsheet.trip.end") === isoOf(OUT.endDate), ev("tsheet.trip"));
  ev("closeTripSheet();");
  // A rejected reverse flight is not evidence that the next departure flies home.
  const CANCELLED = { ...ORPHAN, id: "cancelled" };
  device([CANCELLED, OUT, BACK], TRIAGE);
  ev(`tripsRejected = ["cancelled"]; tripsDismissed = ["cancelled"];`);
  d = await ev("scanCalendar()");
  check("a rejected reverse flight does not turn the next trip into a question",
    d.added === 1 && ev("trips[0].calId") === "xx100", [d, ev("candidates").map(c => c.why)]);

  console.log("\n--- 16. deleting a paired trip lets go of both flights -----------");
  const NEXT_OUT = { ...OUT, id: "next-out", startDate: BACK.startDate + 6 * DAY, endDate: BACK.endDate + 7 * DAY };
  const NEXT_BACK = { ...BACK, id: "next-back", startDate: BACK.startDate + 12 * DAY, endDate: BACK.endDate + 12 * DAY };
  for (const how of ["tsDel", "data-drop"]) {
    device([OUT, BACK, NEXT_OUT, NEXT_BACK], byTitle);
    ev(`home = {label:"Albany, New York",postal:"",lat:42.7,lon:-73.8};
        trips = [{id:"del",calId:"xx100",returnId:"xx101",title:"t",start:"${isoOf(OUT.startDate)}",end:"${isoOf(BACK.endDate)}",
          lat:35.7,lon:139.7,place:"Tokyo",type:"business",styles:["smart"],notifyDays:2,packed:[],
          ${how === "data-drop" ? "needsReview:true," : ""}}]; renderTrips();`);
    if (how === "tsDel") { ev(`openTripSheet(trips[0], false, "")`); doc.getElementById("tsDel").click(); }
    else doc.querySelector('#tripList [data-drop="del"]').click();
    await drain(20);
    d = await ev("scanCalendar()");
    check(`${how === "tsDel" ? "Delete" : "Remove"}: the deleted trip's return invents no trip, and the next one is kept`,
      !ev("trips").some(t => /New York/.test(t.place || "")) &&
      ev("trips").some(t => t.calId === "next-out" && t.end === isoOf(NEXT_BACK.endDate)),
      [ev("trips").map(t => [t.calId, t.place, t.end]), ev("candidates").map(c => c.calId)]);
  }

  console.log("\n--- 17. a rescheduled return moves the trip's end ----------------");
  device([OUT, BACK], TRIAGE);
  d = await ev("scanCalendar()");
  const MOVED = { ...BACK, startDate: BACK.startDate + 4 * DAY, endDate: BACK.endDate + 4 * DAY };
  ev(`Plugins.CapacitorCalendar.listEventsInRange = async () => ({result: ${JSON.stringify([OUT, MOVED])}});`);
  d = await ev("scanCalendar()");
  check("an untouched automatic trip follows its return to the new date",
    ev("trips[0].end") === isoOf(MOVED.endDate) && ev("trips[0].returnId") === "xx101", ev("trips[0]"));
  ev("delete trips[0].auto;");
  ev(`Plugins.CapacitorCalendar.listEventsInRange = async () => ({result: ${JSON.stringify([OUT, BACK])}});`);
  d = await ev("scanCalendar()");
  check("one saved by hand keeps its dates when the return moves",
    ev("trips[0].end") === isoOf(MOVED.endDate), ev("trips[0]"));

  console.log("\n--- 18. the first flight back ends the journey; full-width text ----");
  const MON = DAY0 + 1 * DAY;
  const BOS_OUT = { id: "b1", calendarId: "c1", title: "XX1: New York (JFK) → Boston (BOS)", location: "",
    startDate: MON + 8 * H, endDate: MON + 9 * H };
  const BOS_BACK = { id: "b2", calendarId: "c1", title: "XX2: Boston (BOS) → New York (JFK)", location: "",
    startDate: MON + 18 * H, endDate: MON + 19 * H };
  const THU_OUT = { id: "b3", calendarId: "c1", title: "XX3: Newark (EWR) → Boston (BOS)", location: "",
    startDate: MON + 3 * DAY + 8 * H, endDate: MON + 3 * DAY + 9 * H };
  const FRI_BACK = { id: "b4", calendarId: "c1", title: "XX4: Boston (BOS) → New York (JFK)", location: "",
    startDate: MON + 4 * DAY + 18 * H, endDate: MON + 4 * DAY + 19 * H };
  const week = JSON.stringify([BOS_OUT, BOS_BACK, THU_OUT, FRI_BACK]);
  check("a same-day return closes Monday's journey: Friday's flight is not borrowed",
    ev(`findReturnLeg(${JSON.stringify(BOS_OUT)}, ${week}, new Set())`) === null);
  check("full-width brackets and the から form make a route",
    ev(`JSON.stringify(legRoute({title:"ニューヨーク（JFK）から東京（HND）"}))`) === '{"from":"JFK","to":"HND"}');
  check("full-width letters and arrow too",
    ev(`JSON.stringify(legRoute({title:"ＸＸ１００：ＪＦＫ→ＨＮＤ"}))`) === '{"from":"JFK","to":"HND"}');
  check("and a Japanese outbound pairs with its Japanese return",
    ev(`isReturnLeg({title:"ニューヨーク（JFK）から東京（HND）"}, {title:"東京（HND）からニューヨーク（JFK）"})`) === true);

  console.log("\n--- 19. 'Not a trip' on a paired card is a no to both flights -----");
  const NEXT9 = { ...OUT, id: "next9", startDate: OUT.startDate + 9 * DAY, endDate: OUT.endDate + 9 * DAY };
  const NEXT9B = { ...BACK, id: "next9b", startDate: BACK.startDate + 9 * DAY, endDate: BACK.endDate + 9 * DAY };
  device([OUT, BACK, NEXT9, NEXT9B], { ...TRIAGE, confidence: 0.4 });
  ev(`home = {label:"Albany, New York",postal:"",lat:42.7,lon:-73.8};`);
  d = await ev("scanCalendar()");
  doc.querySelector('#candList [data-dis="xx100"]').click(); await drain(10);
  check("a clearly paired card rejects its return with it",
    ev("tripsRejected").includes("xx101"), ev("tripsRejected"));
  device([OUT, BACK, NEXT9, NEXT9B], byTitle);
  ev(`home = {label:"Albany, New York",postal:"",lat:42.7,lon:-73.8};
      tripsRejected = ["xx100","xx101"]; tripsDismissed = ["xx100","xx101"];`);
  d = await ev("scanCalendar()");
  check("…so the next scan invents no trip, and the next real one adds itself",
    !ev("trips").some(t => /New York/.test(t.place || "")) && ev("trips").some(t => t.calId === "next9"),
    ev("trips").map(t => [t.calId, t.place]));
  // An UNCLEAR card's "return" may be the next trip out: it is left alone.
  ev(`candidates = [{...toCandidate(${JSON.stringify(OUT)}, ${JSON.stringify(BACK)}), unclear:true, guess:{}, why:"x"}];
      tripsRejected = []; tripsDismissed = []; renderTrips();`);
  doc.querySelector('#candList [data-dis="xx100"]').click(); await drain(10);
  check("an unclear card's 'return' is not rejected with it",
    !ev("tripsRejected").includes("xx101"), ev("tripsRejected"));

  console.log("\n--- 20. a cancelled return is let go of ---------------------------");
  device([OUT, BACK], TRIAGE);
  d = await ev("scanCalendar()");
  const REBOOKED = { ...BACK, id: "rebooked", startDate: BACK.startDate + 4 * DAY, endDate: BACK.endDate + 4 * DAY };
  ev(`Plugins.CapacitorCalendar.listEventsInRange = async () => ({result: ${JSON.stringify([OUT, REBOOKED])}});`);
  d = await ev("scanCalendar()");
  check("an automatic trip whose return vanished takes the rebooked one",
    ev("trips[0].returnId") === "rebooked" && ev("trips[0].end") === isoOf(REBOOKED.endDate), ev("trips[0]"));

  console.log("\n--- 21. a same-day outbound follows its return, whatever it does ---");
  const D3 = DAY0 + 3 * DAY;
  const SD_OUT = { id: "sd1", calendarId: "c1", title: "XX5: New York (JFK) → Tokyo Haneda (HND)", location: "",
    startDate: D3 + 8 * H, endDate: D3 + 10 * H };
  const SD_BACK = { id: "sd2", calendarId: "c1", title: "XX6: Tokyo Haneda (HND) → New York (JFK)", location: "",
    startDate: D3 + 3 * DAY + 17 * H, endDate: D3 + 3 * DAY + 20 * H };
  device([SD_OUT, SD_BACK], TRIAGE);
  d = await ev("scanCalendar()");
  check("a same-day outbound with its return becomes a trip",
    ev("trips.length") === 1 && ev("trips[0].end") === isoOf(SD_BACK.endDate), ev("trips"));
  const SD_MOVED = { ...SD_BACK, startDate: SD_BACK.startDate + DAY, endDate: SD_BACK.endDate + DAY };
  ev(`Plugins.CapacitorCalendar.listEventsInRange = async () => ({result: ${JSON.stringify([SD_OUT, SD_MOVED])}});`);
  d = await ev("scanCalendar()");
  check("its return moved a day later: the trip follows",
    ev("trips[0].end") === isoOf(SD_MOVED.endDate), ev("trips"));
  const SD_SAMEDAY = { ...SD_BACK, startDate: D3 + 15 * H, endDate: D3 + 18 * H };
  ev(`Plugins.CapacitorCalendar.listEventsInRange = async () => ({result: ${JSON.stringify([SD_OUT, SD_SAMEDAY])}});`);
  d = await ev("scanCalendar()");
  check("its return moved to departure day: no night, the automatic trip goes",
    ev("trips.length") === 0, ev("trips"));
  device([SD_OUT, SD_BACK], TRIAGE);
  d = await ev("scanCalendar()");
  ev(`Plugins.CapacitorCalendar.listEventsInRange = async () => ({result: ${JSON.stringify([SD_OUT])}});`);
  d = await ev("scanCalendar()");
  check("its return cancelled: no night left, so the automatic trip goes",
    ev("trips.length") === 0, ev("trips"));
  check("…and is not dismissed, so a new return can bring it back",
    !ev("tripsDismissed").includes("sd1"), ev("tripsDismissed"));
  device([OUT, BACK], TRIAGE);
  d = await ev("scanCalendar()");
  ev(`Plugins.CapacitorCalendar.listEventsInRange = async () => ({result: ${JSON.stringify([OUT])}});`);
  d = await ev("scanCalendar()");
  check("an overnight outbound whose return vanished ends where its own flight lands",
    ev("trips.length") === 1 && ev("trips[0].end") === isoOf(OUT.endDate), ev("trips"));

  console.log("\n--- 22. a return not read is not a return cancelled; 30 nights max ---");
  const OTHER_BACK = { ...SD_BACK, id: "sd2w", calendarId: "c2" };
  device([SD_OUT, OTHER_BACK], TRIAGE);
  ev(`Plugins.OutfitAlarm.listCalendars = async () => ({calendars:[
        {id:"c1", title:"Personal", account:"me@example.com", shared:false},
        {id:"c2", title:"Travel", account:"me@example.com", shared:false}]});`);
  d = await ev("scanCalendar()");
  check("a return in a second calendar pairs, and its calendar is recorded",
    ev("trips[0] && trips[0].returnCal") === "c2", ev("trips"));
  ev(`calMode = "some"; calSel = ["c1"];`);
  d = await ev("scanCalendar()");
  check("that calendar unticked: the trip keeps its return and its dates",
    ev("trips.length") === 1 && ev("trips[0].returnId") === "sd2w" && ev("trips[0].end") === isoOf(OTHER_BACK.endDate),
    ev("trips"));
  device([OUT, BACK], TRIAGE);
  d = await ev("scanCalendar()");
  const FAR = { ...BACK, startDate: OUT.startDate + 37 * DAY, endDate: OUT.startDate + 37 * DAY + 3 * H };
  ev(`Plugins.CapacitorCalendar.listEventsInRange = async () => ({result: ${JSON.stringify([OUT, FAR])}});`);
  d = await ev("scanCalendar()");
  check("a return moved past 30 nights is not followed",
    ev("trips[0].end") === isoOf(BACK.endDate), ev("trips"));

  console.log("\n--- 23. the hotel booked during the trip says which Tokyo -------");
  // A fictional hotel, shaped like a real booking's calendar entry.
  const HOTEL = { id: "htl", calendarId: "c1", isAllDay: false, title: "Tokyo hotel: Example Inn",
    location: "1-2-3 Example-cho, Minato-ku, Tokyo 105-0000, Japan",
    startDate: DAY0 + DAY + 1 * H, endDate: DAY0 + DAY + 21 * H };
  device([OUT, HOTEL, BACK], { ...TRIAGE, country: null });
  d = await ev("scanCalendar()");
  check("no country from the model, but the hotel's address: the trip adds itself",
    ev("trips.length") === 1 && Math.abs(ev("trips[0].lat") - 35.69) < 0.1 && ev("candidates.length") === 0,
    [ev("trips"), ev("candidates")]);
  check("…and the address never leaves the phone",
    !JSON.stringify(ev("globalThis.__triaged")).includes("Example-cho") &&
    !JSON.stringify(ev("globalThis.__geoAsked")).includes("Example-cho"), ev("globalThis.__geoAsked"));
  const OSAKA = { ...HOTEL, id: "osk", location: "4-5-6 Example-dori, Kita-ku, Osaka 530-0000, Japan" };
  device([OUT, OSAKA, BACK], { ...TRIAGE, country: null });
  d = await ev("scanCalendar()");
  check("a hotel in another city says nothing about this Tokyo: it still asks",
    ev("trips.length") === 0 && ev("candidates.length") === 1, ev("trips"));
  check("…and the address is not saved with the card",
    !JSON.stringify(ev("candidates")).includes("Example-dori"), ev("candidates"));
  check("a street that only contains the city's name is not the city",
    ev(`stayCountry("Tokyo", ["12 Tokyo Road, Kathmandu, Nepal"])`) === "");
  check("a venue in last place is not a country, and the next address is still read",
    ev(`stayCountry("Tokyo", ["Tokyo, Example Conference Center", ${JSON.stringify(HOTEL.location)}])`) === "Japan");
  check("a US address: the state and ZIP part is not the city, USA is a country",
    ev(`stayCountry("Boston", ["1 Main St, Boston, MA 02110, USA"])`) === "United States");
  check("a hotel in another city first does not stop the search",
    ev(`stayCountry("Tokyo", [${JSON.stringify(OSAKA.location)}, ${JSON.stringify(HOTEL.location)}])`) === "Japan");
  check("a Japanese country name goes to the geocoder in English",
    ev(`stayCountry("Tokyo", ["1-2-3 Example-cho, Minato-ku, Tokyo 105-0000, 日本"])`) === "Japan");
  const NEPAL_BOOKING = { ...HOTEL, id: "npl", location: "Ward 1, Tokyo, Nepal" };
  device([OUT, NEPAL_BOOKING, HOTEL, BACK], { ...TRIAGE, country: null });
  ev(`tripsRejected = ["npl"];`);
  d = await ev("scanCalendar()");
  check("a booking the user rejected is no evidence: the real hotel decides",
    ev("trips.length") === 1 && Math.abs(ev("trips[0].lat") - 35.69) < 0.1, ev("trips"));
  device([OUT, NEPAL_BOOKING, HOTEL, BACK], { ...TRIAGE, country: null });
  d = await ev("scanCalendar()");
  check("two bookings in two countries' Tokyo: it asks",
    ev("trips.length") === 0 && ev("candidates.length") === 1, ev("trips"));
  const BEFORE = { ...NEPAL_BOOKING, id: "bef", startDate: OUT.startDate - 2 * H, endDate: OUT.startDate - 1.75 * H };
  device([OUT, BEFORE, HOTEL, BACK], { ...TRIAGE, country: null });
  d = await ev("scanCalendar()");
  check("an appointment that ends before take-off is not part of the trip",
    ev("trips.length") === 1 && Math.abs(ev("trips[0].lat") - 35.69) < 0.1, ev("trips"));
  const HOTEL_LATER = { ...HOTEL, id: "late", startDate: HOTEL.startDate + 10 * DAY, endDate: HOTEL.endDate + 10 * DAY };
  device([OUT, HOTEL_LATER, BACK], { ...TRIAGE, country: null });
  d = await ev("scanCalendar()");
  check("a hotel outside the trip's dates is not this trip's",
    ev("trips.length") === 0, ev("trips"));

  console.log("\n--- 10. the picker offers each place once -----------------------");
  ev(`fetch = async () => ({ ok: true, json: async () => (${JSON.stringify(NYC)}) });`);
  const nyc = await ev(`geocodeMany("NYC")`);
  check("'NYC' lists New York once, not twice", nyc.length === 1, nyc.map(g => g.place));

  console.log(`\n${passed} passed, ${failed} failed`);
  process.exit(failed ? 1 : 0);
})().catch(e => { console.error(e); process.exit(1); });
