/**
 * hand_day_laundry.test.js — "Why does it show what I already wore yesterday"
 * (user, 2026-12-30). Yesterday was added from "What I wore", and that sheet never
 * put the clothes in the laundry, so the advice offered them again.
 *
 * Pinned:
 *   - a day added by hand puts each washable garment in the laundry at that day's
 *     noon: yesterday's clothes are out of the advice's closet; a garment never
 *     washed (a coat) goes to the history only;
 *   - one already in the laundry that day is not put in twice;
 *   - a day past the wash window lands in what the laundry released, not the queue;
 *   - an edit of a past day moves the laundry with it: the garment taken off loses
 *     that day's record (queue, released, history), the one put on gains one; units
 *     put in by hand stay; today's edit leaves the laundry to the wear sheet; an
 *     undo of an earlier wash cannot bring the garment taken off back;
 *   - deleting a past day takes its wears out of the laundry and the history; its
 *     undo puts back exactly those (pre-push review, 2026-12-30);
 *   - on launch, once: hand days inside the wash window from before this fix go in;
 *     older ones and a second launch add nothing.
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
const g = (id, label, category, group, type, count = 1) => ({id, label, category, group, type, roles: [category],
  colors: ["navy"], warmth: 2, formality: ["casual"], waterproof: false, count});
const CLOSET = [
  g("tee-000001", "white tee", "base", "tops", "t_shirt"),
  g("tee-000002", "grey tee", "base", "tops", "t_shirt"),
  g("trous-grey", "dark grey trousers", "bottoms", "bottoms", "trousers"),
  g("coat-00001", "grey duffle coat", "outer", "outerwear", "coat"),
];
const meteoFetch = async url => {
  const u = String(url);
  if (u.includes("open-meteo.com/v1/forecast")) {
    const day = new URL(u).searchParams.get("start_date"), time = [], t = [];
    for (let h = 0; h < 24; h++) { time.push(`${day}T${String(h).padStart(2, "0")}:00`); t.push(5); }
    return {ok: true, status: 200, json: async () => ({timezone: "UTC", daily: {time: [day], temperature_2m_max: [5],
      temperature_2m_min: [5], apparent_temperature_max: [5], apparent_temperature_min: [5],
      precipitation_probability_max: [0], wind_speed_10m_max: [2], weather_code: [3]},
      hourly: {time, temperature_2m: t, apparent_temperature: t}})};
  }
  return {ok: true, status: 200, json: async () => ({})};
};
const boot = async (store = {}) => {
  const w = new JSDOM(fs.readFileSync(HTML, "utf8"), {runScripts: "dangerously", url: "https://localhost/",
    pretendToBeVisual: true, beforeParse(win) { for (const [k, v] of Object.entries(store)) win.localStorage.setItem(k, v); }}).window;
  await w.eval("appReady");
  w.fetch = meteoFetch;
  return w;
};

(async () => {
  const w = await boot();
  const ev = s => w.eval(s);
  const back = n => ev(`isoAdd(todayISO(),-${n})`);
  const noon = d => ev(`new Date(${JSON.stringify(d)}+"T12:00:00").getTime()`);
  const wl = () => JSON.parse(ev("JSON.stringify(wearLog)"));
  const on = (list, id, d) => list.filter(x => x.itemId === id && ev(`dayISO(${x.wornAt})`) === d);
  const payload = () => JSON.parse(ev("JSON.stringify(closetPayload())")).map(i => i.id);
  const add = async (d, picks, reopen = true) => {
    if (reopen) ev("openHistory()");
    w.document.getElementById("histAdd").click();
    const day = w.document.getElementById("histAddDay");
    day.value = d; day.dispatchEvent(new w.Event("change"));
    ev(`histDraft=${JSON.stringify(picks)}`);
    await ev("saveHistEdit()"); for (let i = 0; i < 6; i++) await drain();
  };
  await ev(`closet=${JSON.stringify(CLOSET)}; wearLog=[]; washedLog=[]; lastWorn={}; saveCloset()`);
  ev(`state.lat=40.7; state.lon=-74.0; home=null; trips=[]; outfitLog=[]`);

  console.log("--- 1. yesterday, added by hand ---------------------------------------");
  const y = back(1);
  check("before: yesterday's clothes are offered", payload().includes("tee-000001") && payload().includes("trous-grey"));
  await add(y, {base: "tee-000001", bottoms: "trous-grey", outer: "coat-00001"});
  check("the day is logged", JSON.parse(ev("JSON.stringify(outfitLog)")).some(e => e.day === y && e.hand));
  check("the tee is in the laundry, at yesterday's noon", on(wl(), "tee-000001", y).length === 1
    && on(wl(), "tee-000001", y)[0].wornAt === noon(y), wl());
  check("the trousers too", on(wl(), "trous-grey", y).length === 1, wl());
  check("the advice no longer gets them", !payload().includes("tee-000001") && !payload().includes("trous-grey"), payload());
  check("the grey tee it did not wear is still offered", payload().includes("tee-000002"));
  check("the coat is not in the laundry", on(wl(), "coat-00001", y).length === 0);
  check("but the history knows it was worn yesterday",
    JSON.parse(ev("JSON.stringify(lastWorn['coat-00001']||[])")).some(t => ev(`dayISO(${t})`) === y));
  check("the coat is still offered", payload().includes("coat-00001"));
  check("saved to disk", on(JSON.parse(await ev(`prefGet("oa.wearlog","[]")`)), "tee-000001", y).length === 1);
  check("the tee's recency says yesterday", JSON.parse(ev("JSON.stringify(recentWorn())"))["tee-000001"] === 1);

  console.log("--- 2. already in the laundry that day -------------------------------");
  ev(`outfitLog=[]; wearLog=[{itemId:"tee-000002",wornAt:${noon(back(2)) + 3600000}}]; washedLog=[]`);
  await add(back(2), {base: "tee-000002"});
  check("not put in twice", on(wl(), "tee-000002", back(2)).length === 1, wl());

  console.log("--- 3. a day past the wash window ------------------------------------");
  ev(`outfitLog=[]; wearLog=[]; washedLog=[]`);
  await add(back(10), {base: "tee-000001"});
  check("not held in the laundry", wl().length === 0, wl());
  const wd = JSON.parse(ev("JSON.stringify(washedLog)"));
  check("kept in what the laundry released", on(wd, "tee-000001", back(10)).length === 1, wd);
  check("so the tee is offered today", payload().includes("tee-000001"));

  console.log("--- 4. editing a past day --------------------------------------------");
  const d = back(2), other = back(3);
  ev(`outfitLog=[{day:${JSON.stringify(d)},occasion:null,temp:5,peak:5,rain:0,wind:0,
      picks:{base:"tee-000001",bottoms:"trous-grey"},chose:[],at:1}];
    wearLog=[{itemId:"tee-000001",wornAt:${noon(d)}},{itemId:"trous-grey",wornAt:${noon(d)}},
             {itemId:"tee-000001",wornAt:${noon(other)}},{itemId:"tee-000001",wornAt:${noon(d) + 5},marked:true}];
    washedLog=[{itemId:"tee-000001",wornAt:${noon(d) - 7},freeAt:${noon(d) + 9}}];
    lastWorn={"tee-000001":[${noon(d)},${noon(other)}]}`);
  ev(`editHistDay(${JSON.stringify(d)})`);
  ev(`histDraft.base="tee-000002"`);
  await ev("saveHistEdit()"); for (let i = 0; i < 4; i++) await drain();
  const after = wl();
  check("the tee taken off loses that day's wear", on(after, "tee-000001", d).filter(x => !x.marked).length === 0, after);
  check("and what the laundry released of it that day",
    on(JSON.parse(ev("JSON.stringify(washedLog)")), "tee-000001", d).length === 0);
  check("and that day in its history", JSON.parse(ev("JSON.stringify(lastWorn['tee-000001'])")).every(t => ev(`dayISO(${t})`) !== d));
  check("its other day stays", on(after, "tee-000001", other).length === 1
    && JSON.parse(ev("JSON.stringify(lastWorn['tee-000001'])")).length === 1);
  check("a unit put in by hand stays", after.some(x => x.itemId === "tee-000001" && x.marked));
  check("the tee put on gains one, that day", on(after, "tee-000002", d).length === 1, after);
  check("the unchanged trousers keep theirs, once", on(after, "trous-grey", d).length === 1);
  const disk = JSON.parse(await ev(`prefGet("oa.wearlog","[]")`));
  check("the edit's laundry is saved to disk", on(disk, "tee-000002", d).length === 1
    && on(disk, "tee-000001", d).filter(x => !x.marked).length === 0, disk);

  console.log("--- 4b. edit after a wash, then undo the wash ------------------------");
  {
    const d = back(1), at = Date.now() - 60000;
    ev(`outfitLog=[{day:${JSON.stringify(d)},occasion:null,temp:5,peak:5,rain:0,wind:0,
        picks:{base:"tee-000001"},chose:[],at:1}];
      wearLog=[{itemId:"tee-000001",wornAt:${noon(d)},washedAt:${at}}]; washedLog=[]; lastWorn={};
      lastWash={at:${at},loads:[ev_load()],wears:[{itemId:"tee-000001",wornAt:${noon(d)}}],dry:false}`
      .replace("ev_load()", JSON.stringify(ev("laundry.loads[0].id"))));
    check("the wash can be undone before the edit", ev("unwashChanges()") === 1);
    ev(`editHistDay(${JSON.stringify(d)})`); ev(`histDraft.base="tee-000002"`);
    await ev("saveHistEdit()"); for (let i = 0; i < 4; i++) await drain();
    check("after the edit, undoing the wash cannot bring the tee back", ev("unwashChanges()") === 0,
      ev("JSON.stringify(lastWash)"));
    const lw = JSON.parse(await ev(`prefGet("oa.lastWash","null")`));
    check("and that is saved", lw && !lw.wears.some(x => x.itemId === "tee-000001"), lw);
    ev("lastWash=null");
  }

  console.log("--- 4c. deleting a day added by mistake, and its undo ----------------");
  {
    const d = back(1);
    ev(`outfitLog=[]; wearLog=[]; washedLog=[]; lastWorn={}`);
    await add(d, {base: "tee-000001", outer: "coat-00001"});
    check("added: the tee is held", !payload().includes("tee-000001"));
    const lwAt = Date.now() - 60000;
    ev(`lastWash={at:${lwAt},loads:[${JSON.stringify(ev("laundry.loads[0].id"))}],
        wears:[{itemId:"tee-000001",wornAt:${noon(d)}}],dry:false}`);
    await ev("saveLastWash()");
    await ev(`deleteHistDay(${JSON.stringify(d)})`); for (let i = 0; i < 4; i++) await drain();
    check("deleted: the tee is offered again", payload().includes("tee-000001") && on(wl(), "tee-000001", d).length === 0, wl());
    check("and not worn yesterday any more", !("tee-000001" in JSON.parse(ev("JSON.stringify(recentWorn())")))
      && !("coat-00001" in JSON.parse(ev("JSON.stringify(recentWorn())"))));
    check("saved so", on(JSON.parse(await ev(`prefGet("oa.wearlog","[]")`)), "tee-000001", d).length === 0);
    const lwDel = JSON.parse(await ev(`prefGet("oa.lastWash","null")`));
    check("the last wash's record forgets it, on disk", lwDel && lwDel.wears.length === 0, lwDel);
    await ev("undoHistDelete()"); for (let i = 0; i < 4; i++) await drain();
    const e = JSON.parse(ev("JSON.stringify(outfitLog)")).find(x => x.day === d);
    check("the undo puts the day back, as it was", e && e.hand && !("took" in e), e);
    check("and the tee back in the laundry", !payload().includes("tee-000001") && on(wl(), "tee-000001", d).length === 1);
    check("and the coat back in the history", JSON.parse(ev("JSON.stringify(recentWorn())"))["coat-00001"] === 1);
    const lwUndo = JSON.parse(await ev(`prefGet("oa.lastWash","null")`));
    check("and the same wash's record back, on disk", lwUndo && lwUndo.at === lwAt && lwUndo.wears.length === 1, lwUndo);
    check("saved so", on(JSON.parse(await ev(`prefGet("oa.wearlog","[]")`)), "tee-000001", d).length === 1);
    // Deleted, then added again: the old undo is gone.
    await ev(`deleteHistDay(${JSON.stringify(d)})`); for (let i = 0; i < 4; i++) await drain();
    check("a delete offers its undo", !!w.document.getElementById("histUndoBtn"));
    await add(d, {base: "tee-000002"}, false);   // from the same open sheet
    check("adding that day again withdraws the undo", ev("histDeleted") === null && !w.document.getElementById("histUndoBtn"));
    check("the laundry holds only the new day", on(wl(), "tee-000002", d).length === 1 && on(wl(), "tee-000001", d).length === 0, wl());
    ev("outfitLog=[]; wearLog=[]; lastWorn={}; lastWash=null");
  }

  console.log("--- 5. editing today ------------------------------------------------");
  const t = back(0);
  ev(`outfitLog=[{day:${JSON.stringify(t)},occasion:null,temp:5,peak:5,rain:0,wind:0,
      picks:{base:"tee-000001"},chose:[],at:1}]; wearLog=[{itemId:"tee-000001",wornAt:Date.now()-1000}]; washedLog=[]`);
  const before = JSON.stringify(wl());
  ev(`editHistDay(${JSON.stringify(t)})`); ev(`histDraft.base="tee-000002"`);
  await ev("saveHistEdit()"); for (let i = 0; i < 4; i++) await drain();
  check("today's edit leaves the laundry to the wear sheet", JSON.stringify(wl()) === before, wl());

  console.log("--- 6. on launch, days added before this fix --------------------------");
  const entry = (day, picks, hand = true) => ({day, occasion: null, temp: 5, peak: 5, rain: 0, wind: 0, picks,
    chose: Object.keys(picks), at: 1, ...(hand ? {hand: true} : {})});
  const seed = {"oa.closet": JSON.stringify(CLOSET), "oa.wearlog": "[]",
    "oa.outfitlog": JSON.stringify([entry(back(9), {base: "tee-000002"}), entry(back(2), {bottoms: "trous-grey"}, false),
                                    entry(back(1), {base: "tee-000001", outer: "coat-00001"})])};
  const w2 = await boot(seed);
  const wl2 = JSON.parse(w2.eval("JSON.stringify(wearLog)"));
  const d2 = s => w2.eval(`dayISO(${s})`);
  check("yesterday's hand day goes in", wl2.some(x => x.itemId === "tee-000001" && d2(x.wornAt) === back(1)), wl2);
  check("a hand day past the window does not", !wl2.some(x => x.itemId === "tee-000002"), wl2);
  check("a day logged on the day is not touched", !wl2.some(x => x.itemId === "trous-grey"), wl2);
  check("the coat to its history only", !wl2.some(x => x.itemId === "coat-00001")
    && JSON.parse(w2.eval("JSON.stringify(lastWorn['coat-00001']||[])")).length === 1);
  check("saved, and noted as done", JSON.parse(w2.localStorage.getItem("oa.wearlog")).length === 1
    && w2.localStorage.getItem("oa.handLaundry") === "1");
  check("the advice skips the tee", !JSON.parse(w2.eval("JSON.stringify(closetPayload())")).some(i => i.id === "tee-000001"));
  const w3 = await boot({...seed, "oa.handLaundry": "1"});
  check("once only: a later launch adds nothing", w3.eval("wearLog.length") === 0, w3.eval("JSON.stringify(wearLog)"));

  console.log(`\n${passed} passed, ${failed} failed`);
  process.exit(failed ? 1 : 0);
})().catch(e => { console.error(e); process.exit(1); });
