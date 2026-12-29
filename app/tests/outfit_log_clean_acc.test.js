/**
 * outfit_log_clean_acc.test.js — What I wore's day sheet (user, 2026-12-29):
 * "Pants has option which I already wore. Accessories are missing."
 *
 * Pinned:
 *   - a garment still in the wash when the day began is not offered: worn the day
 *     before (laundry or a day logged by hand); offered again once washed and dry,
 *     after COOLDOWN_DAYS, or with a second one clean; the day's own wear does not
 *     count; never-washed garments always offered; on a trip the packed qty decides;
 *   - an edit keeps a pick that was dirty that day;
 *   - accessory rows: offered, saved, listed; "Wearing it" logs them too.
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
  g("tee-000001", "white tee", "base", "tops", "t_shirt", 2),
  g("cargo-blk1", "black cargo pants", "bottoms", "bottoms", "cargo"),
  g("cargo-brn1", "brown cargo pants", "bottoms", "bottoms", "cargo"),
  g("trous-grey", "dark grey trousers", "bottoms", "bottoms", "trousers"),
  g("coat-00001", "grey duffle coat", "outer", "outerwear", "coat"),
  g("scarf-0001", "plaid wool scarf", "neck", "accessories", "scarf"),
  g("belt-00001", "brown leather belt", "belt", "accessories", "belt"),
];

(async () => {
  const w = new JSDOM(fs.readFileSync(HTML, "utf8"), {
    runScripts: "dangerously", url: "https://localhost/", pretendToBeVisual: true}).window;
  await w.eval("appReady");
  const ev = s => w.eval(s);
  w.fetch = async url => {
    const u = String(url);
    if (u.includes("open-meteo.com/v1/forecast")) {
      const day = new URL(u).searchParams.get("start_date"), time = [], t = [];
      for (let h = 0; h < 24; h++) { time.push(`${day}T${String(h).padStart(2, "0")}:00`); t.push(3); }
      return {ok: true, status: 200, json: async () => ({timezone: "UTC", daily: {time: [day], temperature_2m_max: [3],
        temperature_2m_min: [3], apparent_temperature_max: [3], apparent_temperature_min: [3],
        precipitation_probability_max: [0], wind_speed_10m_max: [2], weather_code: [3]},
        hourly: {time, temperature_2m: t, apparent_temperature: t}})};
    }
    return {ok: true, status: 200, json: async () => ({})};
  };
  const back = n => ev(`isoAdd(todayISO(),-${n})`);
  const noon = d => ev(`new Date(${JSON.stringify(d)}+"T12:00:00").getTime()`);
  const opts = slot => [...w.document.querySelectorAll(`[data-hslot="${slot}"] option`)].map(o => o.value).filter(Boolean);
  const log = () => JSON.parse(ev("JSON.stringify(outfitLog)"));
  await ev(`closet=${JSON.stringify(CLOSET)}; wearLog=[]; lastWorn={}; saveCloset()`);
  ev(`state.lat=40.7; state.lon=-74.0; home=null; trips=[]; outfitLog=[]`);
  // The phone has kept laundry history for 60 days (washedFrom then = 40 days back).
  ev(`washedSince=Date.now()-60*86400000`);
  const D = back(2);
  const setWears = ws => ev(`wearLog=${JSON.stringify(ws)}`);
  const open = day => { ev("openHistAdd()"); const i = w.document.getElementById("histAddDay");
    i.value = day; i.dispatchEvent(new w.Event("change")); };

  // Black cargo worn the day before D, not washed: in the wash all of D.
  setWears([{itemId: "cargo-blk1", wornAt: noon(back(3))}]);
  open(D);
  check("worn the day before: not offered", !opts("bottoms").includes("cargo-blk1"), opts("bottoms"));
  check("the others are", opts("bottoms").includes("cargo-brn1") && opts("bottoms").includes("trous-grey"),
    opts("bottoms"));
  // Washed and dried before D began.
  setWears([{itemId: "cargo-blk1", wornAt: noon(back(3)), washedAt: noon(back(3)) + 3600000,
    driedAt: noon(back(3)) + 7200000}]);
  open(D);
  check("washed and dry before the day: offered", opts("bottoms").includes("cargo-blk1"), opts("bottoms"));
  // Worn COOLDOWN_DAYS+1 before: free again.
  setWears([{itemId: "cargo-blk1", wornAt: noon(back(2 + 5))}]);
  open(D);
  check("worn five days before: offered", opts("bottoms").includes("cargo-blk1"));
  // Exactly COOLDOWN_DAYS before at noon: held until noon of D, so not offered.
  setWears([{itemId: "cargo-blk1", wornAt: noon(back(2 + 4))}]);
  open(D);
  check("worn four days before: still in the wash", !opts("bottoms").includes("cargo-blk1"));
  // Worn on D itself: that is the day being logged.
  setWears([{itemId: "cargo-blk1", wornAt: noon(D)}]);
  open(D);
  check("the day's own wear does not count", opts("bottoms").includes("cargo-blk1"));
  // Worn after D: irrelevant to D.
  setWears([{itemId: "cargo-blk1", wornAt: noon(back(1))}]);
  open(D);
  check("a later wear does not count", opts("bottoms").includes("cargo-blk1"));
  // Two tees, one dirty: still offered.
  setWears([{itemId: "tee-000001", wornAt: noon(back(3))}]);
  open(D);
  check("one of two dirty: offered", opts("base").includes("tee-000001"));
  setWears([{itemId: "tee-000001", wornAt: noon(back(3))}, {itemId: "tee-000001", wornAt: noon(back(4))}]);
  open(D);
  check("both dirty: not offered", !opts("base").includes("tee-000001"));
  // Never washed: a coat and a scarf worn yesterday are always offered.
  setWears([{itemId: "coat-00001", wornAt: noon(back(3))}, {itemId: "scarf-0001", wornAt: noon(back(3))}]);
  open(D);
  check("never-washed garments are offered", opts("outer").includes("coat-00001") && opts("neck").includes("scarf-0001"));
  // A day logged by hand (never in the laundry) holds what it lists.
  setWears([]);
  ev(`outfitLog=[{day:${JSON.stringify(back(3))},occasion:null,temp:3,peak:3,rain:0,wind:0,
      picks:{bottoms:"trous-grey",base:"tee-000001"},chose:["bottoms"],at:1,hand:true}]`);
  open(D);
  check("a hand-logged day the day before holds its trousers", !opts("bottoms").includes("trous-grey"), opts("bottoms"));
  check("but not a garment owned twice", opts("base").includes("tee-000001"));
  ev(`outfitLog=[{day:${JSON.stringify(back(3))},occasion:null,temp:3,peak:3,rain:0,wind:0,
      picks:{outer:"coat-00001",neck:"scarf-0001"},chose:[],at:1,hand:true}]`);
  open(D);
  check("a hand-logged coat and scarf are still offered", opts("outer").includes("coat-00001")
    && opts("neck").includes("scarf-0001"), {o: opts("outer"), n: opts("neck")});
  ev(`outfitLog=[{day:${JSON.stringify(back(9))},occasion:null,temp:3,peak:3,rain:0,wind:0,
      picks:{bottoms:"trous-grey"},chose:[],at:1,hand:true}]`);
  open(D);
  check("a hand-logged day long before does not", opts("bottoms").includes("trous-grey"));
  // A hand-logged day the laundry also has: counted once.
  ev(`outfitLog=[{day:${JSON.stringify(back(3))},occasion:null,temp:3,peak:3,rain:0,wind:0,
      picks:{base:"tee-000001"},chose:[],at:1,hand:true}]`);
  setWears([{itemId: "tee-000001", wornAt: noon(back(3))}]);
  open(D);
  check("a day in both the log and the laundry counts once", opts("base").includes("tee-000001"));
  // A day logged with "Wearing it" went through the laundry: once washed, dried and
  // pruned by saveCloset, it is clean — not counted again from the log (pre-push review).
  ev(`outfitLog=[{day:${JSON.stringify(back(3))},occasion:null,temp:3,peak:3,rain:0,wind:0,
      picks:{bottoms:"trous-grey"},chose:[],at:1}]`);
  setWears([{itemId: "trous-grey", wornAt: noon(back(3)), washedAt: noon(back(3)) + 3600000,
    driedAt: noon(back(3)) + 7200000}]);
  await ev("saveCloset()");
  check("saveCloset pruned the dried wear", ev("wearLog.length") === 0);
  open(D);
  check("a laundered Wearing-it day is clean after the prune", opts("bottoms").includes("trous-grey"), opts("bottoms"));
  // ...and still dirty while the laundry holds it.
  setWears([{itemId: "trous-grey", wornAt: noon(back(3))}]);
  await ev("saveCloset()");
  open(D);
  check("an unwashed Wearing-it day still holds it", !opts("bottoms").includes("trous-grey"), opts("bottoms"));
  // Worn before D, washed only TODAY: dirty all of D, even once saveCloset prunes it.
  ev("outfitLog=[]; washedLog=[]");
  const nowMs = ev("Date.now()");
  setWears([{itemId: "trous-grey", wornAt: noon(back(3)), washedAt: nowMs - 2 * 3600000, driedAt: nowMs - 3600000}]);
  await ev("saveCloset()");
  check("pruned from the laundry", ev("wearLog.length") === 0 && ev("washedLog.length") === 1);
  open(D);
  check("washed only today: still dirty on the day", !opts("bottoms").includes("trous-grey"), opts("bottoms"));
  // After a restart too: the history is saved.
  const saved = JSON.parse(await ev(`prefGet("oa.washed","[]")`));
  check("the history is saved", saved.length === 1 && saved[0].itemId === "trous-grey");
  await ev("saveCloset()");
  check("saving again does not double it", ev("washedLog.length") === 1);
  // A hand-added day the laundry also had, washed before D: clean, after the prune.
  ev(`washedLog=[]; outfitLog=[{day:${JSON.stringify(back(3))},occasion:null,temp:3,peak:3,rain:0,wind:0,
      picks:{bottoms:"trous-grey"},chose:[],at:1,hand:true}]`);
  setWears([{itemId: "trous-grey", wornAt: noon(back(3)), washedAt: noon(back(3)) + 3600000,
    driedAt: noon(back(3)) + 7200000}]);
  await ev("saveCloset()");
  open(D);
  check("a hand day the laundry washed before the day is clean", opts("bottoms").includes("trous-grey"), opts("bottoms"));
  // A drying wear past its passive timer, put back as waiting: the old wear stays
  // in the history, held until now.
  ev("washedLog=[]; outfitLog=[]; laundry.dryHours=72");
  setWears([{itemId: "trous-grey", wornAt: noon(back(6)), washedAt: noon(back(2))}]);   // dry tomorrow noon
  const y = back(1);
  check("drying through yesterday before the change", ev(`dirtyOn("trous-grey",${JSON.stringify(y)})`) === 1);
  ev(`setWaiting(closet.find(i=>i.id==="trous-grey"),1)`);
  check("put back as waiting: reset to now", ev("wearLog.length") === 1 && ev("wearLog[0].marked") === true,
    ev("JSON.stringify(wearLog)"));
  check("and yesterday it was still drying", ev(`dirtyOn("trous-grey",${JSON.stringify(y)})`) === 1,
    ev("JSON.stringify(washedLog)"));
  ev("washedLog=[]; laundry.dryHours=24"); setWears([]);

  // A wash undone: the restored live wear and its archived copy count once.
  ev("washedLog=[]; outfitLog=[]");
  setWears([{itemId: "tee-000001", wornAt: noon(back(3)), washedAt: nowMs - 2 * 3600000, driedAt: nowMs - 3600000}]);
  await ev("saveCloset()");
  ev(`wearLog.push({itemId:"tee-000001",wornAt:${noon(back(3))}})`);   // what unwashSteps restores
  open(D);
  check("a wash undone counts the wear once (one of two tees clean)", opts("base").includes("tee-000001"), opts("base"));
  await ev("saveCloset()");
  ev(`wearLog[0].washedAt=Date.now()-2000; wearLog[0].driedAt=Date.now()-1000`);
  await ev("saveCloset()");
  check("washed again: one archived record, replaced", ev("washedLog.length") === 1
    && ev("washedLog[0].freeAt") > nowMs - 600000, ev("JSON.stringify(washedLog)"));
  // A drying-time change settles dried wears into the history first.
  ev("washedLog=[]; laundry.dryHours=1");
  setWears([{itemId: "trous-grey", wornAt: noon(back(3)), washedAt: nowMs - 2 * 3600000}]);
  w.document.getElementById("dryHours").value = "24";
  await w.document.getElementById("dryHours").onchange(); await drain();
  check("a drying-time change keeps the released wear", ev("washedLog.length") === 1 && ev("wearLog.length") === 0,
    ev("JSON.stringify(washedLog)"));
  open(D);
  check("so the day it was dirty stays dirty", !opts("bottoms").includes("trous-grey"), opts("bottoms"));
  // "This many are waiting" lowered by hand: clean from now, dirty before.
  ev("washedLog=[]; laundry.dryHours=24");
  setWears([{itemId: "trous-grey", wornAt: noon(back(3))}]);
  ev(`setWaiting(closet.find(i=>i.id==="trous-grey"),0)`);
  check("lowering the waiting count keeps the wear", ev("washedLog.length") === 1 && ev("wearLog.length") === 0);
  open(D);
  check("and the day before stays dirty", !opts("bottoms").includes("trous-grey"), opts("bottoms"));
  ev("washedLog=[]; outfitLog=[]"); setWears([]);

  // Two tees put in the laundry by hand together, released today: both dirty before —
  // on a day the log has (for other clothes), so only `marked` says they count.
  ev(`washedLog=[]; outfitLog=[{day:${JSON.stringify(back(3))},occasion:null,temp:3,peak:3,rain:0,wind:0,
      picks:{bottoms:"cargo-brn1"},chose:[],at:1}]`); setWears([]);
  ev(`setWaiting(closet.find(i=>i.id==="tee-000001"),2,${noon(back(3))})`);
  check("two units put in together get distinct times",
    ev("new Set(wearLog.map(w=>w.wornAt)).size") === 2 && ev("wearLog.length") === 2);
  ev(`setWaiting(closet.find(i=>i.id==="tee-000001"),0)`);
  check("both released into the history", ev("washedLog.length") === 2);
  open(D);
  check("so neither tee was clean the day before", !opts("base").includes("tee-000001"), opts("base"));
  ev("washedLog=[]"); setWears([]);
  // A Wearing-it day corrected from one pair of trousers to another: the log decides.
  ev(`outfitLog=[{day:${JSON.stringify(back(3))},occasion:null,temp:3,peak:3,rain:0,wind:0,
      picks:{bottoms:"trous-grey"},chose:[],at:1}]`);
  setWears([{itemId: "trous-grey", wornAt: noon(back(3))}]);
  ev(`editHistDay(${JSON.stringify(back(3))})`);
  await ev(`histDraft.bottoms="cargo-brn1"; saveHistEdit()`); await drain();
  open(D);
  check("a corrected day frees what it no longer lists", opts("bottoms").includes("trous-grey"), opts("bottoms"));
  check("and holds what it now lists", !opts("bottoms").includes("cargo-brn1"), opts("bottoms"));
  ev("outfitLog=[]; washedLog=[]"); setWears([]);

  ev("washedLog=[]"); setWears([{itemId: "coat-00001", wornAt: noon(back(3))}]);
  await ev("saveCloset()");
  check("a never-washed wear is not kept as history", ev("washedLog.length") === 0 && ev("wearLog.length") === 0);
  // Old history goes.
  ev(`washedLog=[{itemId:"trous-grey",wornAt:Date.now()-41*86400000,freeAt:Date.now()-40*86400000}]; wearLog=[]`);
  await ev("saveCloset()");
  check("history older than 40 days is dropped", ev("washedLog.length") === 0);
  ev("outfitLog=[]; washedLog=[]"); setWears([]);

  // A day with no laundry record from before the phone kept history: maybe washed.
  ev(`washedSince=Date.now()-86400000; outfitLog=[{day:${JSON.stringify(back(3))},occasion:null,temp:3,peak:3,
      rain:0,wind:0,picks:{bottoms:"trous-grey"},chose:[],at:1}]`);
  open(D);
  check("no record from before the history began: not hidden", opts("bottoms").includes("trous-grey"), opts("bottoms"));
  ev(`outfitLog[0].hand=true`);
  open(D);
  check("a day added by hand still holds it", !opts("bottoms").includes("trous-grey"), opts("bottoms"));
  ev(`washedSince=Date.now()-60*86400000; outfitLog=[]`);
  // History begun partway through the day of the wear: that day is not covered.
  ev(`washedSince=new Date(${JSON.stringify(back(3))}+"T15:00:00").getTime(); outfitLog=[{day:${JSON.stringify(back(3))},
      occasion:null,temp:3,peak:3,rain:0,wind:0,picks:{bottoms:"trous-grey"},chose:[],at:1}]`);
  open(D);
  check("a wear on the day history began is not assumed unwashed", opts("bottoms").includes("trous-grey"), opts("bottoms"));
  ev(`washedSince=new Date(${JSON.stringify(back(3))}+"T00:00:00").getTime()`);
  open(D);
  check("a day covered from midnight is", !opts("bottoms").includes("trous-grey"), opts("bottoms"));
  ev("outfitLog=[]");
  // Older than the 40-day history (kept 200 days): no record is no evidence.
  ev(`washedSince=Date.now()-200*86400000`);
  const old = back(70);
  ev(`outfitLog=[{day:${JSON.stringify(back(72))},occasion:null,temp:3,peak:3,rain:0,wind:0,
      picks:{bottoms:"trous-grey"},chose:[],at:1},{day:${JSON.stringify(old)},occasion:null,temp:3,peak:3,rain:0,
      wind:0,picks:{bottoms:"cargo-brn1"},chose:[],at:1}]`);
  ev(`editHistDay(${JSON.stringify(old)})`);
  check("an old day's edit hides nothing it has no record of", opts("bottoms").includes("trous-grey"), opts("bottoms"));
  w.document.getElementById("histEditCancel").click();
  // A long drying time is honoured past the four-day cooldown.
  ev(`outfitLog=[{day:${JSON.stringify(back(7))},occasion:null,temp:3,peak:3,rain:0,wind:0,
      picks:{bottoms:"trous-grey"},chose:[],at:1}]; laundry.dryHours=72`);
  setWears([{itemId: "trous-grey", wornAt: noon(back(7)), washedAt: noon(back(4))}]);
  open(D);
  check("still drying when the day began: held, though worn five days before", !opts("bottoms").includes("trous-grey"),
    opts("bottoms"));
  ev("outfitLog=[]; washedLog=[]; laundry.dryHours=24"); setWears([]);

  // A trip: packed qty 1 of two tees, worn the day before → not offered.
  ev(`trips=[{id:"trp-1",title:"Away",start:${JSON.stringify(back(5))},end:${JSON.stringify(back(1))},lat:35.6,lon:139.7,
      packed:[{id:"tee-000001",qty:1},{id:"cargo-blk1",qty:1},{id:"scarf-0001",qty:1}]}]`);
  setWears([{itemId: "tee-000001", wornAt: noon(back(3))}]);
  open(D);
  check("on a trip the packed count decides", !opts("base").includes("tee-000001"), opts("base"));
  check("on a trip only packed accessories", JSON.stringify(opts("neck")) === '["scarf-0001"]' && !opts("belt").length,
    {neck: opts("neck"), belt: opts("belt")});
  // Laundry left at home is not the suitcase's: worn the day before the trip, the
  // clean one of two was packed.
  setWears([{itemId: "tee-000001", wornAt: noon(back(6))}]);
  open(D);
  check("a wear from before the trip does not count against the suitcase", opts("base").includes("tee-000001"),
    opts("base"));
  ev("trips=[]"); setWears([]);

  // Edit keeps a dirty pick it already holds.
  ev(`outfitLog=[{day:${JSON.stringify(D)},occasion:null,temp:3,peak:3,rain:0,wind:0,
      picks:{bottoms:"cargo-blk1"},chose:[],at:1}]`);
  setWears([{itemId: "cargo-blk1", wornAt: noon(back(3))}]);
  ev(`editHistDay(${JSON.stringify(D)})`);
  const sel = w.document.querySelector('[data-hslot="bottoms"]');
  check("an edit keeps a pick dirty that day", sel.value === "cargo-blk1" &&
    sel.selectedOptions[0].textContent === "black cargo pants", sel.value);
  w.document.getElementById("histEditCancel").click();
  ev("outfitLog=[]"); setWears([]);

  // Accessories: rows, saved, listed.
  open(D);
  check("accessory rows are offered", opts("neck").includes("scarf-0001") && opts("belt").includes("belt-00001"));
  ev(`histDraft.bottoms="trous-grey"; histDraft.neck="scarf-0001"; histDraft.belt="belt-00001"`);
  await ev("saveHistEdit()"); for (let i = 0; i < 5; i++) await drain();
  const e = log().find(x => x.day === D);
  check("accessories are saved", e && e.picks.neck === "scarf-0001" && e.picks.belt === "belt-00001", e);
  check("and are their own picks", e && e.chose.includes("neck") && e.chose.includes("belt"), e && e.chose);
  check("an added day is marked as never in the laundry", e && e.hand === true, e);
  const row = w.document.querySelector(`[data-hday="${D}"]`);
  check("and listed", row && /plaid wool scarf/.test(row.textContent) && /brown leather belt/.test(row.textContent));

  // "Wearing it": the entry keeps accessories, and what was served marks none of them.
  const entry = JSON.parse(ev(`JSON.stringify(makeEntry({occasion:"off",temp:3,peak:5,rain:0,wind:0},
    {bottoms:"trous-grey",neck:"scarf-0001",umbrella:null},{bottoms:"trous-grey",neck:"scarf-0001"}))`));
  check("Wearing it logs accessories", entry.picks.neck === "scarf-0001" && !("umbrella" in entry.picks), entry);
  check("served accessories are not choices", entry.chose.length === 0, entry.chose);

  // A restart reads the history back, dropping malformed records.
  const w2 = new JSDOM(fs.readFileSync(HTML, "utf8"), {runScripts: "dangerously", url: "https://localhost/",
    pretendToBeVisual: true, beforeParse(win) { win.localStorage.setItem("oa.washed",
      JSON.stringify([{itemId: "x", wornAt: 1, freeAt: 2}, {itemId: "y"}, null]));
      win.localStorage.setItem("oa.washedSince", "12345"); }}).window;
  await w2.eval("appReady");
  check("a restart reads the history back", w2.eval("JSON.stringify(washedLog)") === '[{"itemId":"x","wornAt":1,"freeAt":2}]',
    w2.eval("JSON.stringify(washedLog)"));
  check("and when it began", w2.eval("washedSince") === 12345);
  // Units from before unitAt that share one time are set apart on load, and kept apart.
  const T0 = Date.now() - 3 * 86400000;
  const w4 = new JSDOM(fs.readFileSync(HTML, "utf8"), {runScripts: "dangerously", url: "https://localhost/",
    pretendToBeVisual: true, beforeParse(win) {
      win.localStorage.setItem("oa.closet", JSON.stringify(CLOSET));
      win.localStorage.setItem("oa.wearlog", JSON.stringify([{itemId: "tee-000001", wornAt: T0, marked: true},
        {itemId: "tee-000001", wornAt: T0, marked: true}, {itemId: "cargo-blk1", wornAt: T0}])); }}).window;
  await w4.eval("appReady");
  const wl4 = JSON.parse(w4.eval("JSON.stringify(wearLog)"));
  check("legacy shared times are set apart on load", wl4.length === 3 && new Set(wl4.map(x => x.itemId + "@" + x.wornAt)).size === 3
    && wl4.filter(x => x.wornAt === T0).length === 2, wl4);
  check("and saved so", JSON.parse(w4.localStorage.getItem("oa.wearlog")).filter(x => x.wornAt === T0).length === 2);
  w4.eval(`for(const w of wearLog) w.washedAt=Date.now()-2000, w.driedAt=Date.now()-1000`);
  await w4.eval("saveCloset()");
  check("both tees reach the history", JSON.parse(w4.eval("JSON.stringify(washedLog)")).filter(x => x.itemId === "tee-000001").length === 2);
  const w3 = new JSDOM(fs.readFileSync(HTML, "utf8"), {runScripts: "dangerously", url: "https://localhost/",
    pretendToBeVisual: true}).window;
  await w3.eval("appReady");
  const began = +w3.localStorage.getItem("oa.washedSince");
  check("a first launch notes when the history began", began > 0 && began === w3.eval("washedSince"), began);

  console.log(`\n${passed} passed, ${failed} failed`);
  process.exit(failed ? 1 : 0);
})().catch(e => { console.error(e); process.exit(1); });
