/**
 * outfit_log_add_day.test.js — "I need ability to add what I wore on the day I don't
 * have a log" (user, 2026-12-29).
 *
 * Pinned:
 *   - "Add a day you didn't log" opens on the latest day missing, yesterday at most,
 *     30 days back at least (trips are kept 30 days: further back a day away would
 *     get home's weather); the kind of day follows the office days;
 *   - saving looks up THAT day's weather where they were (a trip that covers it, else
 *     home, else the advice's place) and logs the raw felt 08-19 coldest / warmest
 *     hour, rain and wind; every line is their own pick;
 *   - the entry reaches the push snapshot; what was worn goes to the laundry;
 *   - refused: a day already logged, today, a day past the window, nothing picked,
 *     one garment twice; a day a full log would prune at once; a weather failure
 *     saves nothing and says why;
 *   - a lookup still running when its sheet is dismissed saves nothing and leaves the
 *     next sheet alone (pre-push review, 2026-12-29);
 *   - on a packed trip's day the rows offer only the suitcase; another day redraws
 *     them, keeping the picks that day could still hold; a trip day's Edit keeps an
 *     unpacked pick, by name (user, 2026-12-29);
 *   - an earlier day's Edit still works after an add.
 *
 * Loads the REAL app/www/index.html in jsdom. Run: npm test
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
const drain = () => new Promise(r => setTimeout(r, 0));
const item = (id, label, category) => ({id, label, category, group: category === "bottoms" ? "bottoms" : "tops",
  type: category === "bottoms" ? "chinos" : "t_shirt", roles: [category], colors: ["navy"], warmth: 2,
  formality: ["casual"], waterproof: false, count: 2});
const CLOSET = [item("tee-000001", "navy tee", "base"), item("tee-000002", "grey tee", "base"),
                item("chino-0001", "beige chinos", "bottoms")];

/* One day of Open-Meteo: air 2° at 08:00 rising 1° an hour; feels 6° colder at 08:00
   (capped at 4 colder → felt -2), otherwise feels = air. 20:00 is colder still but
   outside the 08-19 window. */
function meteo(day) {
  const time = [], air = [], feel = [];
  for (let h = 0; h < 24; h++) {
    time.push(`${day}T${String(h).padStart(2, "0")}:00`);
    const a = h < 8 ? 0 : h <= 19 ? 2 + (h - 8) : -10;
    air.push(a); feel.push(h === 8 ? a - 6 : a);
  }
  return {timezone: "Europe/Paris", daily: {time: [day], temperature_2m_max: [13], temperature_2m_min: [-10],
    apparent_temperature_max: [13], apparent_temperature_min: [-10], precipitation_probability_max: [70],
    wind_speed_10m_max: [9.4], weather_code: [61]},
    hourly: {time, temperature_2m: air, apparent_temperature: feel}};
}

(async () => {
  const w = new JSDOM(fs.readFileSync(HTML, "utf8"), {
    runScripts: "dangerously", url: "https://localhost/", pretendToBeVisual: true}).window;
  await w.eval("appReady");
  const ev = s => w.eval(s);
  const asked = [];
  let fail = false;
  w.fetch = async url => {
    const u = String(url);
    if (u.includes("open-meteo.com/v1/forecast")) {
      asked.push(u);
      if (fail) return {ok: false, status: 503, json: async () => ({error: true, reason: "overloaded"})};
      return {ok: true, status: 200, json: async () => meteo(new URL(u).searchParams.get("start_date"))};
    }
    return {ok: true, status: 200, json: async () => ({})};
  };
  const today = ev("todayISO()");
  const back = n => ev(`isoAdd(todayISO(),-${n})`);
  const log = () => JSON.parse(ev("JSON.stringify(outfitLog)"));
  const err = () => w.document.getElementById("histEditErr").textContent;
  const shown = () => w.document.getElementById("histEditWrap").classList.contains("show");
  const save = async () => { await ev("saveHistEdit()"); for (let i = 0; i < 5; i++) await drain(); };
  await ev(`closet=${JSON.stringify(CLOSET)}; wearLog=[]; lastWorn={}; saveCloset()`);
  ev(`state.lat=40.7; state.lon=-74.0; home=null; trips=[]`);
  // Yesterday is logged; the day before is the latest missing.
  ev(`outfitLog=[{day:${JSON.stringify(back(1))},occasion:"off",temp:5,peak:8,rain:0,wind:1,
      picks:{base:"tee-000001",bottoms:"chino-0001"},chose:[],at:1}]; saveOutfitLog()`);
  const d2 = back(2), dow2 = new Date(d2 + "T12:00:00").getDay();
  ev(`state.officeDays=[${dow2}]`);

  ev("openHistory()");
  w.document.getElementById("histAdd").click();
  const day = w.document.getElementById("histAddDay");
  check("opens the add sheet", shown() && !w.document.getElementById("histAddHead").hidden);
  check("starts on the latest day not logged", day.value === d2, day.value);
  check("yesterday is the last day offered", day.max === back(1), day.max);
  check("30 days back is the first", day.min === back(30), day.min);
  check("kind of day follows the office days", w.document.getElementById("histAddKind").value === "office");
  day.value = back(3); day.dispatchEvent(new w.Event("change"));
  check("kind of day follows the date picked", w.document.getElementById("histAddKind").value !== "office");
  day.value = d2; day.dispatchEvent(new w.Event("change"));

  // Nothing picked → refused, no weather asked.
  await save();
  check("nothing picked is refused", /at least one/.test(err()) && log().length === 1 && !asked.length, err());
  // One garment twice is refused (the tee in base... and nowhere else can it go — use histDraft).
  ev(`histDraft.base="tee-000001"; histDraft.mid="tee-000001"`);
  await save();
  check("one garment in two places is refused", /one place/.test(err()) && log().length === 1, err());
  ev(`histDraft.mid=null`);

  // A day already logged is refused.
  day.value = back(1);
  await save();
  check("a day already logged is refused", /already in the list/.test(err()) && log().length === 1, err());
  day.value = today;
  await save();
  check("today is refused", /to yesterday/.test(err()) && log().length === 1, err());
  day.value = back(31);
  await save();
  check("a day past 30 is refused", /to yesterday/.test(err()) && log().length === 1, err());

  // Weather down → nothing saved, the sheet stays with a reason.
  day.value = d2; fail = true;
  await save();
  check("a weather failure saves nothing", log().length === 1 && shown() && err().length > 0, err());
  check("and the form can be changed again", [...w.document.querySelectorAll(
    "#histAddDay,#histAddKind,#histEditList select,#histEditSave")].every(x => !x.disabled));
  fail = false; asked.length = 0;

  // Saved.
  w.document.getElementById("histAddKind").value = "wfh";
  ev(`histDraft.bottoms="chino-0001"`);
  await save();
  const e = log().find(x => x.day === d2);
  check("the day is added and the sheet closes", !!e && !shown(), {e, err: err()});
  check("asked for that day's weather", asked.length === 1 && asked[0].includes(`start_date=${d2}&end_date=${d2}`)
    && !asked[0].includes("forecast_days"), asked);
  check("at the advice's place when there is no trip or home", asked[0].includes("latitude=40.7"), asked[0]);
  check("temp is the coldest felt hour 08-19", e && e.temp === -2, e && e.temp);
  check("peak is the warmest felt hour 08-19", e && e.peak === 13, e && e.peak);
  check("rain and wind come with it", e && e.rain === 70 && e.wind === 9, e);
  check("the kind of day picked is kept", e && e.occasion === "wfh", e && e.occasion);
  check("the outfit is kept", e && e.picks.base === "tee-000001" && e.picks.bottoms === "chino-0001", e);
  check("every line is their own pick", e && JSON.stringify(e.chose) === '["base","bottoms"]', e && e.chose);
  check("the log stays in day order", JSON.stringify(log().map(x => x.day)) === JSON.stringify([d2, back(1)]));
  // Into the laundry as if worn that day (user, 2026-12-30): two days back is still held.
  const wl2 = JSON.parse(ev("JSON.stringify(wearLog)"));
  check("what was worn goes to the laundry, at that day's noon",
    wl2.length === 2 && wl2.every(x => ev(`dayISO(${x.wornAt})`) === d2 && !x.marked)
    && wl2.some(x => x.itemId === "tee-000001") && wl2.some(x => x.itemId === "chino-0001"), wl2);
  const push = JSON.parse(await ev(`prefGet("oa.pushPayload","null")`) || "null");
  check("the push snapshot carries the added day",
    !!push && JSON.stringify(push).includes(d2), push && Object.keys(push));
  check("listed in What I wore", w.document.querySelector(`[data-hday="${d2}"]`) !== null);

  // A trip covering the day: its place; otherwise home.
  const d5 = back(5), d6 = back(6);
  ev(`trips=[{id:"trp-1",title:"Away",start:${JSON.stringify(d5)},end:${JSON.stringify(d5)},lat:35.68,lon:139.69}];
      home={label:"Home",lat:51.5,lon:-0.12}`);
  for (const d of [d5, d6]) {
    ev("openHistAdd()");
    w.document.getElementById("histAddDay").value = d;
    ev(`histDraft.base="tee-000002"`);
    await save();
  }
  check("a trip day uses the trip's place", asked.some(u => u.includes(`start_date=${d5}`) && u.includes("latitude=35.68")),
    asked);
  check("a day at home uses home", asked.some(u => u.includes(`start_date=${d6}`) && u.includes("latitude=51.5")), asked);
  check("both added", log().length === 4, log().map(x => x.day));

  // A lookup that outlives its sheet: dismissed mid-lookup, another day opened.
  let release; const gate = new Promise(r => { release = r; });
  const plain = w.fetch;
  w.fetch = async url => { await gate; return plain(url); };
  const d8 = back(8), d9 = back(9);
  ev("openHistAdd()");
  w.document.getElementById("histAddDay").value = d8;
  ev(`histDraft.base="tee-000001"`);
  const slow = ev("saveHistEdit()");
  await drain();
  const ctl = () => [...w.document.querySelectorAll("#histAddDay,#histAddKind,#histEditList select,#histEditSave")];
  check("the form is frozen while the weather loads", ctl().length >= 4 && ctl().every(x => x.disabled),
    ctl().map(x => x.id || x.dataset.hslot));
  w.document.getElementById("histEditCancel").click();
  ev("openHistAdd()");
  w.document.getElementById("histAddDay").value = d9;
  ev(`histDraft.base="tee-000002"`);
  check("the next sheet can save while the old lookup runs",
    !w.document.getElementById("histEditSave").disabled);
  release(); await slow; for (let i = 0; i < 5; i++) await drain();
  check("a dismissed lookup saves nothing", !log().some(x => x.day === d8), log().map(x => x.day));
  check("and leaves the next sheet open with its picks",
    shown() && ev("histDraft.base") === "tee-000002" && w.document.getElementById("histAddDay").value === d9);
  // Dismissed with the backdrop and nothing reopened: still nothing saved.
  let release2; const gate2 = new Promise(r => { release2 = r; });
  w.fetch = async url => { await gate2; return plain(url); };
  const d11 = back(11);
  ev("openHistAdd()");
  w.document.getElementById("histAddDay").value = d11;
  ev(`histDraft.base="tee-000001"`);
  const slow2 = ev("saveHistEdit()");
  await drain();
  const wrap = w.document.getElementById("histEditWrap");
  wrap.dispatchEvent(new w.MouseEvent("click", {bubbles: true}));
  release2(); await slow2; for (let i = 0; i < 5; i++) await drain();
  check("dismissed and not reopened: nothing saved", !log().some(x => x.day === d11), log().map(x => x.day));
  ev("openHistAdd()");
  w.document.getElementById("histAddDay").value = d9;
  ev(`histDraft.base="tee-000002"`);
  w.fetch = plain;
  await save();
  check("the next sheet then saves its own day", log().some(x => x.day === d9) && !log().some(x => x.day === d8));
  // A slow write after the weather came back: a sheet opened meanwhile stays open.
  let release3; const gate3 = new Promise(r => { release3 = r; });
  const pset = w.eval("prefSet");
  w.prefSet = async (k, v) => { if (k === "oa.outfitlog") await gate3; return pset(k, v); };
  const d12 = back(12);
  ev("openHistAdd()");
  w.document.getElementById("histAddDay").value = d12;
  ev(`histDraft.base="tee-000001"`);
  const slow3 = ev("saveHistEdit()");
  for (let i = 0; i < 5; i++) await drain();
  ev("openHistAdd()");
  w.document.getElementById("histAddDay").value = back(13);
  ev(`histDraft.base="tee-000002"`);
  release3(); await slow3; for (let i = 0; i < 5; i++) await drain();
  w.prefSet = pset;
  check("a slow save leaves a sheet opened meanwhile open with its picks",
    shown() && ev("histAdding") && ev("histDraft.base") === "tee-000002", log().map(x => x.day));
  check("and its own day is kept", log().some(x => x.day === d12));
  w.document.getElementById("histEditCancel").click();

  // A full log: a day older than all of it would be pruned at once, so it is refused.
  // Within 30 days only the 48 KB cap can do that: 29 newer days, each 1.7 KB.
  const keep = JSON.stringify(log());
  const fat = [];
  for (let n = 1; n <= 29; n++) fat.push({day: back(n), occasion: null, temp: 5, peak: 8, rain: 0, wind: 0,
    picks: {base: "tee-000001"}, chose: [], at: 1, note: "x".repeat(1600)});
  ev(`outfitLog=${JSON.stringify(fat.reverse())}`);
  ev("openHistAdd()"); asked.length = 0;
  w.document.getElementById("histAddDay").value = back(30);
  ev(`histDraft.base="tee-000002"`);
  await save();
  check("a day a full log would drop at once is refused, no weather asked",
    /list is full/.test(err()) && shown() && !asked.length && !log().some(x => x.day === back(30)), err());
  ev(`outfitLog=${keep}`);

  // A packed trip's day: only the suitcase.
  const opts = slot => [...w.document.querySelectorAll(`[data-hslot="${slot}"] option`)].map(o => o.value).filter(Boolean);
  const dt = back(15), dh = back(16);
  ev(`trips=[{id:"trp-2",title:"Away",start:${JSON.stringify(dt)},end:${JSON.stringify(dt)},lat:35.68,lon:139.69,
      packed:[{id:"tee-000002",qty:1},{id:"chino-0001",qty:1}]}]`);
  ev("openHistAdd()");
  const inp = w.document.getElementById("histAddDay");
  inp.value = dh; inp.dispatchEvent(new w.Event("change"));
  check("a day at home offers the whole closet", JSON.stringify(opts("base")) === '["tee-000001","tee-000002"]',
    opts("base"));
  const pick = (slot, id) => { const el = w.document.querySelector(`[data-hslot="${slot}"]`);
    el.value = id; el.dispatchEvent(new w.Event("change")); };
  pick("base", "tee-000001"); pick("bottoms", "chino-0001");
  inp.value = dt; inp.dispatchEvent(new w.Event("change"));
  check("a trip day offers only what was packed", JSON.stringify(opts("base")) === '["tee-000002"]', opts("base"));
  check("a pick not packed is dropped, a packed one kept",
    !ev("histDraft.base") && ev("histDraft.bottoms") === "chino-0001", ev("JSON.stringify(histDraft)"));
  pick("base", "tee-000002");
  await save();
  const et = log().find(x => x.day === dt);
  check("the trip day saves the packed outfit", et && et.picks.base === "tee-000002" && et.picks.bottoms === "chino-0001", et);
  // Edit of a trip day that holds an unpacked garment: kept, by its name.
  ev(`outfitLog=outfitLog.map(x=>x.day===${JSON.stringify(dt)}?{...x,picks:{...x.picks,base:"tee-000001"}}:x)`);
  ev(`editHistDay(${JSON.stringify(dt)})`);
  const sel = w.document.querySelector('[data-hslot="base"]');
  check("a trip day's edit offers the suitcase plus what it holds",
    JSON.stringify(opts("base")) === '["tee-000001","tee-000002"]' && sel.value === "tee-000001"
    && sel.selectedOptions[0].textContent === "navy tee", {o: opts("base"), t: sel.selectedOptions[0].textContent});
  w.document.getElementById("histEditCancel").click();
  ev("trips=[]");

  // Edit after an add is an edit again, not an add.
  ev(`editHistDay(${JSON.stringify(d2)})`);
  check("edit hides the day picker", w.document.getElementById("histAddHead").hidden);
  const before = asked.length;
  await ev(`histDraft.base="tee-000002"; saveHistEdit()`); await drain();
  const e2 = log().find(x => x.day === d2);
  check("edit changes that day without a weather lookup",
    e2.picks.base === "tee-000002" && e2.temp === -2 && asked.length === before, e2);

  console.log(`\n${passed} passed, ${failed} failed`);
  process.exit(failed ? 1 : 0);
})().catch(e => { console.error(e); process.exit(1); });
