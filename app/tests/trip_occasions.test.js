/**
 * trip_occasions.test.js — what each trip day is for, read from the calendar (2026-12-26).
 *
 * User: "Check if it's reading job interview associated with an office tour and a
 * dinner." It was not: the packing request carried the trip's type and styles only,
 * and the interview morning was dressed like any other. Now the phone reads the
 * ticked calendars over the trip and sends, per day, only the KIND of what is on —
 * interview, formal, work, dinner — never a title. The sheet says what each planned
 * morning is dressed for. All events here are fictional.
 *
 * Run: npm test   (or: node tests/trip_occasions.test.js)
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
const ev = (c) => w.eval(c);
const drain = async (n = 8) => { for (let i = 0; i < n; i++) await new Promise(r => setTimeout(r, 0)); };
const kinds = (t) => JSON.parse(ev(`JSON.stringify(occasionKinds(${JSON.stringify(t)}))`));

// A trip a week out, in Tokyo time; instants built in UTC so the test runs anywhere.
const day = (n) => new Date(Date.now() + n * 86400000).toISOString().slice(0, 10);
const START = day(7), MID = day(8), END = day(9);
const local = (iso) => new Date(`${iso}T00:00:00`).getTime();
const utc = (iso, h) => Date.parse(`${iso}T00:00:00Z`) + h * 3600000;
const TRIP = { id: "t1", calId: "out1", returnId: "back1", place: "Tokyo, Tokyo, JP", start: START, end: END,
  type: "business", styles: ["smart", "casual"], lat: 35.68, lon: 139.77, tz: "Asia/Tokyo", packed: [], notifyDays: 2 };
const EVENTS = [
  // The flights that made it a trip: never an occasion, whatever their titles say.
  { id: "out1", calendarId: "c1", isAllDay: false, title: "Sky Air XX100: New York (JFK) → Tokyo Haneda (HND)",
    startDate: utc(START, -10), endDate: utc(START, 4) },
  { id: "back1", calendarId: "c1", isAllDay: false, title: "Sky Air XX101: Tokyo Haneda (HND) → New York (JFK), interview trip",
    startDate: utc(END, 7), endDate: utc(END, 20) },
  // 17:30-21:00 in Tokyo on the middle day (08:30-12:00 UTC).
  { id: "iv", calendarId: "c1", isAllDay: false, title: "Final interview and dinner",
    location: "Example Tower, Tokyo", startDate: utc(MID, 8.5), endDate: utc(MID, 12) },
  // 00:30 in Tokyo on the last day is still the day before in UTC (and in New York).
  { id: "late", calendarId: "c1", isAllDay: false, title: "Charity gala",
    startDate: utc(MID, 15.5), endDate: utc(MID, 16.5) },
  { id: "hotel", calendarId: "c1", isAllDay: true, title: "Stay at Example Hotel Tokyo",
    startDate: local(START), endDate: local(END) },
  // All day, as the phone's calendar dates them (local midnights, end exclusive).
  { id: "conf", calendarId: "c1", isAllDay: true, title: "Annual conference",
    startDate: local(START), endDate: local(day(11)) },
  { id: "wed", calendarId: "c1", isAllDay: true, title: "Wedding", startDate: local(START), endDate: local(MID) },
  // A flight inside the trip that is not one of its two legs: still a flight.
  { id: "hop", calendarId: "c1", isAllDay: false, title: "Sky Air XX300: Tokyo Haneda (HND) → Osaka (ITM) after the interview",
    startDate: utc(START, 1), endDate: utc(START, 2) },
  { id: "park", calendarId: "c1", isAllDay: false, title: "Airport parking drop-off",
    startDate: utc(START, -13), endDate: utc(START, -12) },
  // In a calendar nobody ticked: not read.
  { id: "shared", calendarId: "c9", isAllDay: false, title: "Wedding rehearsal dinner",
    startDate: utc(MID, 3), endDate: utc(MID, 5) },
  // After the trip.
  { id: "after", calendarId: "c1", isAllDay: false, title: "Board meeting",
    startDate: utc(day(12), 1), endDate: utc(day(12), 2) },
];

(async () => {
  await ev("appReady");

  console.log("\n--- 1. which kinds a title names --------------------------------");
  check("an interview followed by a dinner is both", JSON.stringify(kinds("Final interview and dinner")) === '["interview","dinner"]',
    kinds("Final interview and dinner"));
  check("Japanese: 面接 is an interview, 会食 a dinner", JSON.stringify(kinds("最終面接・会食")) === '["interview","dinner"]',
    kinds("最終面接・会食"));
  check("full-width letters are read (NFKC)", JSON.stringify(kinds("ＣＬＩＥＮＴ　ＭＥＥＴＩＮＧ")) === '["work"]',
    kinds("ＣＬＩＥＮＴ　ＭＥＥＴＩＮＧ"));
  check("an office tour is work", JSON.stringify(kinds("Office tour with the team")) === '["work"]');
  check("a wedding is formal", JSON.stringify(kinds("Wedding")) === '["formal"]');
  check("an interviewer's training is not an interview", kinds("Interviewer training").length === 0,
    kinds("Interviewer training"));
  check("parking, a hotel, a flight name nothing",
    kinds("Airport parking drop-off").length + kinds("Stay at Example Hotel Tokyo").length +
    kinds("Sky Air XX100: New York (JFK) → Tokyo Haneda (HND)").length === 0);

  console.log("\n--- 2. the date is the destination's ----------------------------");
  const inst = Date.parse("2027-01-12T15:00:00Z");      // 00:00 on the 13th in Tokyo
  check("an instant just past midnight in Tokyo is the Tokyo date",
    ev(`dateAt(${inst}, "Asia/Tokyo")`) === "2027-01-13", ev(`dateAt(${inst}, "Asia/Tokyo")`));
  check("and the New York date in New York", ev(`dateAt(${inst}, "America/New_York")`) === "2027-01-12");
  check("an unknown zone falls back to the phone's date", ev(`dateAt(${inst}, "Not/AZone")`) === ev(`dayISO(${inst})`));

  console.log("\n--- 3. the packing request carries kinds, never titles ----------");
  ev(`
    Plugins.OutfitAlarm = Object.assign(Plugins.OutfitAlarm || {}, { listCalendars: async () => ({calendars:[
      {id:"c1", title:"Personal", account:"me@example.com", shared:false},
      {id:"c9", title:"Family", account:"someone@example.com", shared:true}]}) });
    Plugins.CapacitorCalendar = {
      checkPermission: async () => ({result:"granted"}),
      listEventsInRange: async () => ({result: ${JSON.stringify(EVENTS)} }),
    };
    calMode = "all"; calSel = [];
    home = {label:"Princeton, New Jersey",postal:"",lat:40.35,lon:-74.66};
  `);
  const sent = [];
  w.fetch = async (url, opts) => {
    if (String(url).endsWith("/packing")) {
      const b = JSON.parse(opts.body); sent.push(b);
      const days = [START, MID, END].map(d => ({ date: d, lo: 4, hi: 10, desc: "Clear", rain: 5, wind: 3, code: 1, emoji: "x" }));
      return { ok: true, status: 200, json: async () => ({
        trip: { nDays: 3, type: "business", styles: ["smart"], truncated: false },
        forecast: { mode: "forecast", days, summary: { mode: "forecast", nDays: 3, loMin: 4, hiMax: 10, rainDays: 0, isSnow: false } },
        pack: [], gaps: [], packing_text: "• x", closetUsed: true, travel: true,
        plan: [{ date: START, travel: true, for: ["travel"], picks: {} },
               { date: MID, travel: false, for: ["an interview", "a dinner out"], picks: {} }] }) };
    }
    return { ok: true, status: 200, json: async () => ({}) };
  };
  await ev(`openPacking(${JSON.stringify(TRIP)})`);
  await drain();
  const body = sent[0] || {};
  const occ = (body.occasions || []).map(o => `${o.date} ${o.kind}`).sort();
  check("one request went out", sent.length === 1, sent.length);
  check("the interview and the dinner, on the Tokyo date",
    occ.includes(`${MID} interview`) && occ.includes(`${MID} dinner`), occ);
  check("a gala after midnight in Tokyo is on the next Tokyo day", occ.includes(`${END} formal`) &&
    !occ.includes(`${MID} formal`), occ);
  check("an all-day conference counts on every trip day it covers, and no further",
    [START, MID, END].every(d => occ.includes(`${d} work`)) && !occ.some(o => o.startsWith(day(10))), occ);
  check("an all-day wedding is formal on its day only", occ.includes(`${START} formal`) &&
    !occ.includes(`${MID} formal`), occ);
  check("nothing from the flights (whatever their titles say), the hotel, the parking, an unticked calendar or after the trip",
    occ.length === 7 && !occ.includes(`${END} interview`) && !occ.includes(`${START} interview`), occ);
  const raw = JSON.stringify(body);
  check("no title leaves the phone", !/interview and dinner|gala|Wedding|conference|Example/i.test(raw), raw.slice(0, 300));

  console.log("\n--- 4. the sheet says what a morning is dressed for -------------");
  const heads = [...w.document.querySelectorAll("#pkPlan .planHead")].map(h => h.textContent.replace(/\s+/g, " ").trim());
  check("the travel day says travel day, once", /travel day/.test(heads[0] || "") && !/for travel/.test(heads[0] || ""), heads);
  check("the interview morning says what it is for", /for an interview and a dinner out/.test(heads[1] || ""), heads);

  console.log("\n--- 5. the trip's own entry is the trip, not an occasion --------");
  const own = [{ id: "trip1", calendarId: "c1", isAllDay: true, title: "Tokyo: client meetings all week",
    startDate: local(START), endDate: local(day(10)) }];
  ev(`Plugins.CapacitorCalendar.listEventsInRange = async () => ({result: ${JSON.stringify(own)} })`);
  const got = JSON.parse(await ev(`tripOccasions(${JSON.stringify({ ...TRIP, calId: "trip1", returnId: null })}).then(JSON.stringify)`));
  check("an entry saved as a trip by hand, with no flight codes, is not its own occasion", got.length === 0, got);

  console.log("\n--- 6. no calendar is a trip with no events ----------------------");
  ev(`Plugins.CapacitorCalendar = undefined`);
  sent.length = 0;
  await ev(`openPacking(${JSON.stringify(TRIP)})`);
  await drain();
  check("the request still goes, without occasions", sent.length === 1 && !("occasions" in sent[0]), sent[0] && Object.keys(sent[0]));

  console.log(`\n${passed} passed, ${failed} failed`);
  process.exit(failed ? 1 : 0);
})();
