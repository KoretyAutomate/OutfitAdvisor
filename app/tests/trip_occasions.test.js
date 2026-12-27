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
const utc = (iso, h) => Date.parse(`${iso}T00:00:00Z`) + h * 3600000;
const TRIP = { id: "t1", calId: "out1", returnId: "back1", place: "Tokyo, Tokyo, JP", start: START, end: END,
  type: "business", styles: ["smart", "casual"], lat: 35.68, lon: 139.77, tz: "Asia/Tokyo", packed: [], notifyDays: 2 };
// As OutfitAlarm.listInstances returns them: one row per OCCURRENCE, all-day ones dated
// by the native layer in UTC (day..endDay, inclusive).
const timed = (id, title, cal, begin, end) => ({ eventId: id, calendarId: cal, title, allDay: false, begin, end,
  day: "", endDay: "", location: "" });
const allDay = (id, title, cal, first, last) => ({ eventId: id, calendarId: cal, title, allDay: true,
  begin: Date.parse(`${first}T00:00:00Z`), end: Date.parse(`${last}T00:00:00Z`) + 86400000, day: first, endDay: last });
const EVENTS = [
  // The flights that made it a trip: never an occasion, whatever their titles say.
  timed("out1", "Sky Air XX100: New York (JFK) → Tokyo Haneda (HND)", "c1", utc(START, -10), utc(START, 4)),
  timed("back1", "Sky Air XX101: Tokyo Haneda (HND) → New York (JFK), interview trip", "c1", utc(END, 7), utc(END, 20)),
  // 17:30-21:00 in Tokyo on the middle day (08:30-12:00 UTC).
  timed("iv", "Final interview and dinner", "c1", utc(MID, 8.5), utc(MID, 12)),
  // 00:30 in Tokyo on the last day is still the day before in UTC (and in New York).
  timed("late", "Charity gala", "c1", utc(MID, 15.5), utc(MID, 16.5)),
  allDay("hotel", "Stay at Example Hotel Tokyo", "c1", START, MID),
  // A conference that began before the trip and runs past it: its occurrence overlaps.
  allDay("conf", "Annual conference", "c1", day(5), day(11)),
  allDay("wed", "Wedding", "c1", START, START),
  // A flight inside the trip that is not one of its two legs: still a flight.
  timed("hop", "Sky Air XX300: Tokyo Haneda (HND) → Osaka (ITM) after the interview", "c1", utc(START, 1), utc(START, 2)),
  timed("park", "Airport parking drop-off", "c1", utc(START, -13), utc(START, -12)),
  // In a calendar nobody ticked: never asked for (and dropped again if returned).
  timed("shared", "Wedding rehearsal dinner", "c9", utc(MID, 3), utc(MID, 5)),
  // A timed workshop from the evening before the trip to the middle day's afternoon
  // (Tokyo): every trip date it covers, though it began before the trip.
  timed("ws", "Partner workshop", "c1", utc(day(6), 9), utc(MID, 6)),
  // After the trip.
  timed("after", "Board meeting", "c1", utc(day(12), 1), utc(day(12), 2)),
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
  // A WebView whose ICU writes en-CA month first: the date is still ISO (Codex review).
  ev(`window.__RealDTF = Intl.DateTimeFormat;
      Intl.DateTimeFormat = function(loc, o) { const f = new __RealDTF("en-US", o);
        return { format: d => f.format(d), formatToParts: d => f.formatToParts(d) }; };`);
  const mdy = ev(`dateAt(${inst}, "Asia/Tokyo")`);
  ev(`Intl.DateTimeFormat = __RealDTF`);
  check("a month-first locale still gives YYYY-MM-DD", mdy === "2027-01-13", mdy);

  console.log("\n--- 3. the packing request carries kinds, never titles ----------");
  ev(`
    Plugins.OutfitAlarm = Object.assign(Plugins.OutfitAlarm || {}, { listCalendars: async () => ({calendars:[
      {id:"c1", title:"Personal", account:"me@example.com", shared:false},
      {id:"c9", title:"Family", account:"someone@example.com", shared:true}]}) });
    Plugins.CapacitorCalendar = { checkPermission: async () => ({result:"granted"}) };
    Plugins.OutfitAlarm.listInstances = async (q) => { globalThis.__asked = q; return {instances: ${JSON.stringify(EVENTS)} }; };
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
  await ev(`closet = [{id:"itm-trouser1", label:"grey wool trousers", category:"bottoms", group:"bottoms",
    type:"trousers", roles:["bottoms"], colors:["grey"], warmth:4, formality:["smart"], waterproof:false,
    count:1, dirty:0, level:4, material:"wool", pattern:"solid"}]; saveCloset()`);
  await ev(`openPacking(${JSON.stringify(TRIP)})`);
  await drain();
  const body = sent[0] || {};
  const tr = (body.closet || [])[0] || {};
  check("each garment goes with the readings the planner judges by (itemMeta)",
    tr.level === 4 && tr.material === "wool" && tr.pattern === "solid" && tr.availableCount === 1, tr);
  const occ = (body.occasions || []).map(o => `${o.date} ${o.kind}`).sort();
  check("one request went out", sent.length === 1, sent.length);
  check("the interview and the dinner, on the Tokyo date",
    occ.includes(`${MID} interview`) && occ.includes(`${MID} dinner`), occ);
  check("a gala after midnight in Tokyo is on the next Tokyo day", occ.includes(`${END} formal`) &&
    !occ.includes(`${MID} formal`), occ);
  check("only the ticked calendar was asked for", JSON.stringify(ev("globalThis.__asked.calendarIds")) === '["c1"]',
    ev("globalThis.__asked"));
  check("an all-day conference begun before the trip counts on every trip day, and no further",
    [START, MID, END].every(d => occ.includes(`${d} work`)) && !occ.some(o => o.startsWith(day(10))), occ);
  check("a timed workshop spanning days counts on each trip day it covers (here masked by the conference: see 5)",
    occ.includes(`${START} work`) && occ.includes(`${MID} work`), occ);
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
  const own = [allDay("trip1", "Tokyo: client meetings all week", "c1", START, day(10))];
  ev(`Plugins.OutfitAlarm.listInstances = async () => ({instances: ${JSON.stringify(own)} })`);
  const got = JSON.parse(await ev(`tripOccasions(${JSON.stringify({ ...TRIP, calId: "trip1", returnId: null })}).then(JSON.stringify)`));
  check("an entry saved as a trip by hand, with no flight codes, is not its own occasion", got.length === 0, got);

  // A timed dinner series across the trip, begun before it: each trip day it covers,
  // in Tokyo dates, and none after it.
  const span = [timed("ds", "Team dinners", "c1", utc(day(6), 10), utc(END, 2))];
  ev(`Plugins.OutfitAlarm.listInstances = async () => ({instances: ${JSON.stringify(span)} })`);
  const sp = JSON.parse(await ev(`tripOccasions(${JSON.stringify(TRIP)}).then(JSON.stringify)`)).map(o => o.date);
  check("a timed event over several days is on every trip day it covers", JSON.stringify(sp) === JSON.stringify([START, MID, END]), sp);
  const ends = [timed("ds2", "Team dinners", "c1", utc(START, 10), utc(MID, 15))];   // ends at 00:00 on END, Tokyo
  ev(`Plugins.OutfitAlarm.listInstances = async () => ({instances: ${JSON.stringify(ends)} })`);
  const en = JSON.parse(await ev(`tripOccasions(${JSON.stringify(TRIP)}).then(JSON.stringify)`)).map(o => o.date);
  check("an event ending at midnight is not on the day after", JSON.stringify(en) === JSON.stringify([START, MID]), en);

  // Begun six weeks before the trip and ending after it: the trip's dates, all of them.
  const long = [allDay("sec", "Client onsite", "c1", day(-35), day(20)),
                timed("sec2", "Client onsite", "c1", utc(day(-35), 0), utc(day(20), 0))];
  for (const one of long) {
    ev(`Plugins.OutfitAlarm.listInstances = async () => ({instances: ${JSON.stringify([one])} })`);
    const lg = JSON.parse(await ev(`tripOccasions(${JSON.stringify(TRIP)}).then(JSON.stringify)`)).map(o => o.date);
    check(`a long ${one.allDay ? "all-day" : "timed"} entry begun weeks before still covers every trip day`,
      JSON.stringify(lg) === JSON.stringify([START, MID, END]), lg);
  }

  // A one-day all-day entry is a UTC midnight; west of Greenwich that is the evening
  // before, locally. Its date is the native layer's `day`, never the local reading
  // (Codex review, 2026-12-26: in New York a wedding on the 12th also landed on the 11th).
  const oneDay = [allDay("w2", "Wedding", "c1", MID, MID)];
  ev(`Plugins.OutfitAlarm.listInstances = async () => ({instances: ${JSON.stringify(oneDay)} })`);
  const wed = JSON.parse(await ev(`tripOccasions(${JSON.stringify(TRIP)}).then(JSON.stringify)`));
  check("a one-day all-day wedding is on its own day only", JSON.stringify(wed) === JSON.stringify([{ date: MID, kind: "formal" }]), wed);

  console.log("\n--- 6. no calendar is a trip with no events ----------------------");
  ev(`Plugins.OutfitAlarm.listInstances = undefined`);
  sent.length = 0;
  await ev(`openPacking(${JSON.stringify(TRIP)})`);
  await drain();
  check("the request still goes, without occasions", sent.length === 1 && !("occasions" in sent[0]), sent[0] && Object.keys(sent[0]));

  console.log(`\n${passed} passed, ${failed} failed`);
  process.exit(failed ? 1 : 0);
})();
