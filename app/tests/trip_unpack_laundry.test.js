/**
 * trip_unpack_laundry.test.js — "Laundry isn't added after the trip for what's been
 * packed" (user, 2026-12-31; asked, they chose: everything packed).
 *
 * Pinned:
 *   - the day after a packed trip ends, every washable unit packed goes in the
 *     laundry, worn or not; coats, shoes and accessories do not;
 *   - units the trip's own wears hold already count toward what was packed: a
 *     garment worn on the trip is not put in twice; two packed, one worn → one more;
 *   - they are `marked` (in the laundry, not a day worn): the advisor's history does
 *     not say they were worn;
 *   - once per trip; saved to disk with the trip marked; a toast says how many;
 *   - not while the trip is still on (its last day included), nor for an unpacked
 *     trip; a trip ended past the wash window is marked and adds nothing;
 *   - it runs at launch, and on coming back to the foreground after midnight;
 *   - a trip day logged, edited or deleted after the unpack swaps a packed unit for
 *     a worn one and back, never adding or freeing one (pre-push review, 2026-12-31).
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
  g("tee-000001", "white long-sleeve crewneck", "inner", "tops", "t_shirt", 2),
  g("shirt-0001", "navy button-up shirt", "base", "tops", "dress_shirt"),
  g("sweat-0001", "black v-neck sweater", "mid", "tops", "sweater"),
  g("trous-grey", "dark grey trousers", "bottoms", "bottoms", "trousers"),
  g("chino-0001", "beige chinos", "bottoms", "bottoms", "chinos"),     // not packed
  g("coat-00001", "grey duffle coat", "outer", "outerwear", "coat"),
  g("boots-0001", "black suede chukka boots", "footwear", "footwear", "boots"),
  g("glove-0001", "black leather gloves", "hands", "accessories", "gloves"),
];
const iso = n => { const d = new Date(); d.setDate(d.getDate() - n);
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`; };
const PACKED = [["tee-000001", 2], ["shirt-0001", 1], ["sweat-0001", 1], ["trous-grey", 1], ["coat-00001", 1],
  ["boots-0001", 1], ["glove-0001", 1]].map(([id, qty]) => ({id, qty}));
const trip = (id, start, end, packed = PACKED) => ({id, title: "Tokyo", place: "Tokyo", start, end, lat: 35.7, lon: 139.7,
  type: "business", styles: ["smart"], notifyDays: 2, laundryBefore: false, packed});
const boot = async store => {
  const w = new JSDOM(fs.readFileSync(HTML, "utf8"), {runScripts: "dangerously", url: "https://localhost/",
    pretendToBeVisual: true, beforeParse(win) {
      for (const [k, v] of Object.entries(store)) win.localStorage.setItem(k, typeof v === "string" ? v : JSON.stringify(v)); }}).window;
  await w.eval("appReady");
  for (let i = 0; i < 4; i++) await drain();
  return w;
};
const noonOf = d => new Date(d + "T12:00:00").getTime();

(async () => {
  console.log("--- 1. home the day after: everything packed goes in -----------------");
  // Worn on the trip: one of the two tees, and the trousers (still held).
  const worn = [{itemId: "tee-000001", wornAt: noonOf(iso(2))}, {itemId: "trous-grey", wornAt: noonOf(iso(1))}];
  const w = await boot({"oa.closet": CLOSET, "oa.wearlog": worn, "oa.trips": [trip("t1", iso(3), iso(1))]});
  const ev = s => w.eval(s);
  const wl = JSON.parse(ev("JSON.stringify(wearLog)"));
  const of = id => wl.filter(x => x.itemId === id);
  check("the tee: two packed, one worn → one more, two in all", of("tee-000001").length === 2
    && of("tee-000001").filter(x => x.marked).length === 1, of("tee-000001"));
  check("the shirt and the sweater go in, unworn", of("shirt-0001").length === 1 && of("sweat-0001").length === 1, wl);
  check("the trousers worn on the trip are not put in twice", of("trous-grey").length === 1 && !of("trous-grey")[0].marked);
  check("the coat, boots and gloves do not go in", !of("coat-00001").length && !of("boots-0001").length && !of("glove-0001").length);
  check("what was not packed stays out", !of("chino-0001").length);
  check("put in as unworn: not in the wear history", !JSON.parse(ev("JSON.stringify(recentWorn())"))["shirt-0001"]);
  check("the advice no longer offers them", !JSON.parse(ev("JSON.stringify(closetPayload())")).some(i =>
    ["tee-000001", "shirt-0001", "sweat-0001", "trous-grey"].includes(i.id)));
  check("the trip is marked as unpacked, on disk", JSON.parse(w.localStorage.getItem("oa.trips"))[0].unpacked === true);
  check("the laundry is saved", JSON.parse(w.localStorage.getItem("oa.wearlog")).length === 5);
  check("a toast says so", /3 packed items put in the laundry/.test(w.document.getElementById("toast").textContent),
    w.document.getElementById("toast").textContent);

  console.log("--- 2. once only -------------------------------------------------------");
  const w2 = await boot({"oa.closet": CLOSET, "oa.wearlog": w.localStorage.getItem("oa.wearlog"),
    "oa.trips": w.localStorage.getItem("oa.trips")});
  check("a second launch adds nothing", w2.eval("wearLog.length") === 5, w2.eval("JSON.stringify(wearLog)"));
  w2.eval("wearLog=[]");
  check("nor after the laundry is done", w2.eval("unpackTrips()") === -1 && w2.eval("wearLog.length") === 0);

  console.log("--- 3. not yet, not packed, too long ago -------------------------------");
  const w3 = await boot({"oa.closet": CLOSET, "oa.wearlog": [], "oa.trips": [trip("on", iso(2), iso(0)),
    trip("bare", iso(4), iso(2), []), trip("old", iso(12), iso(10))]});
  check("not on the trip's last day", !JSON.parse(w3.localStorage.getItem("oa.trips")).find(t => t.id === "on").unpacked
    && w3.eval("wearLog.length") === 0, w3.eval("JSON.stringify(wearLog)"));
  check("a trip with nothing packed puts nothing in", !JSON.parse(w3.localStorage.getItem("oa.trips")).find(t => t.id === "bare").unpacked);
  check("a trip past the wash window is marked, adding nothing",
    JSON.parse(w3.localStorage.getItem("oa.trips")).find(t => t.id === "old").unpacked === true);
  check("no toast when nothing went in", !/put in the laundry/.test(w3.document.getElementById("toast").textContent));
  // The ongoing trip ends at midnight; coming back to the foreground the day after unpacks it.
  w3.eval(`trips.find(t=>t.id==="on").end=${JSON.stringify(iso(1))}`);
  Object.defineProperty(w3.document, "hidden", {configurable: true, get: () => false});
  w3.document.dispatchEvent(new w3.Event("visibilitychange"));
  for (let i = 0; i < 30; i++) await drain();
  await new Promise(r => setTimeout(r, 50));
  check("back in the foreground after the trip: in it goes", w3.eval("wearLog.length") === 5
    && JSON.parse(w3.localStorage.getItem("oa.trips")).find(t => t.id === "on").unpacked === true,
    w3.eval("JSON.stringify(wearLog)"));

  console.log("--- 4. washed on the trip still goes in --------------------------------");
  const T = Date.now() - 86400000;
  const w4 = await boot({"oa.closet": CLOSET, "oa.trips": [trip("t4", iso(3), iso(1))],
    "oa.wearlog": [{itemId: "shirt-0001", wornAt: noonOf(iso(3)), washedAt: T - 1000, driedAt: T}]});
  const live4 = JSON.parse(w4.eval("JSON.stringify(wearLog)")).filter(x => x.itemId === "shirt-0001" && x.marked);
  check("a shirt washed and dried on the trip goes in with the rest", live4.length === 1, w4.eval("JSON.stringify(wearLog)"));

  console.log("--- 5. never past what is owned; a crash between the saves -----------");
  // One shirt, worn today (after the trip) before the app opened: already all held.
  const w5 = await boot({"oa.closet": CLOSET, "oa.trips": [trip("t5", iso(3), iso(1))],
    "oa.wearlog": [{itemId: "shirt-0001", wornAt: Date.now() - 60000}]});
  check("a garment already fully held gets no more", JSON.parse(w5.eval("JSON.stringify(wearLog)"))
    .filter(x => x.itemId === "shirt-0001").length === 1, w5.eval("JSON.stringify(wearLog)"));
  // Stopped after the laundry was saved but before the trip was: the next launch
  // runs again and adds nothing twice.
  const w6 = await boot({"oa.closet": CLOSET, "oa.trips": [trip("t6", iso(3), iso(1))],
    "oa.wearlog": w.localStorage.getItem("oa.wearlog")});
  check("run again after a stop between the saves: nothing twice", w6.eval("wearLog.length") === 5,
    w6.eval("JSON.stringify(wearLog)"));
  // The laundry reaches disk before the trip mark does.
  const w7 = await boot({"oa.closet": CLOSET, "oa.wearlog": [], "oa.trips": []});
  const order = [];
  w7.eval("trips=[" + JSON.stringify(trip("t7", iso(3), iso(1))) + "]");
  const origSet = w7.eval("prefSet");
  w7.prefSetSpy = (k, v) => { order.push(k); return origSet(k, v); };
  w7.eval("prefSet=(k,v)=>window.prefSetSpy(k,v)");
  await w7.eval("unpackAndSave()");
  check("the laundry is saved before the trip is marked",
    order.indexOf("oa.wearlog") >= 0 && order.indexOf("oa.wearlog") < order.indexOf("oa.trips"), order);

  console.log("--- 6. the history changes a trip day after the unpack ----------------");
  {
    const C2 = CLOSET.map(i => i.id === "shirt-0001" ? {...i, count: 2} : i);
    const fetchStub = async url => {
      const u = String(url);
      if (u.includes("open-meteo.com/v1/forecast")) {
        const day = new URL(u).searchParams.get("start_date"), time = [], tt = [];
        for (let h = 0; h < 24; h++) { time.push(`${day}T${String(h).padStart(2, "0")}:00`); tt.push(5); }
        return {ok: true, status: 200, json: async () => ({timezone: "UTC", daily: {time: [day], temperature_2m_max: [5],
          temperature_2m_min: [5], apparent_temperature_max: [5], apparent_temperature_min: [5],
          precipitation_probability_max: [0], wind_speed_10m_max: [2], weather_code: [3]},
          hourly: {time, temperature_2m: tt, apparent_temperature: tt}})};
      }
      return {ok: true, status: 200, json: async () => ({})};
    };
    const one = [{id: "shirt-0001", qty: 1}, {id: "sweat-0001", qty: 1}];
    const day = iso(2);
    // A: two shirts owned, one packed and unpacked; then a trip day is logged by hand.
    const a = await boot({"oa.closet": C2, "oa.wearlog": [], "oa.trips": [trip("ta", iso(3), iso(1), one)]});
    a.fetch = fetchStub;
    a.eval("state.lat=40.7; state.lon=-74.0; home=null");
    const shirts = x => JSON.parse(x.eval("JSON.stringify(wearLog)")).filter(r => r.itemId === "shirt-0001");
    check("unpacked: one shirt in, as packed", shirts(a).length === 1 && shirts(a)[0].marked);
    a.eval("openHistory()"); a.document.getElementById("histAdd").click();
    const inp = a.document.getElementById("histAddDay"); inp.value = day; inp.dispatchEvent(new a.Event("change"));
    a.eval(`histDraft={base:"shirt-0001"}`);
    await a.eval("saveHistEdit()"); for (let i = 0; i < 6; i++) await drain();
    const unit0 = JSON.stringify(shirts(a));
    check("a trip day logged after: the packed unit stands for it, untouched", JSON.stringify(shirts(a)) === unit0
      && shirts(a).length === 1 && shirts(a)[0].marked, shirts(a));
    check("and the history learns the day", a.eval(`recentWorn()["shirt-0001"]`) === 2);
    check("so the other shirt is still offered", a.eval(`avail(closet.find(i=>i.id==="shirt-0001"))`) === 1);
    // C: edited to the sweater: the shirt goes back to packed, the sweater becomes worn.
    a.eval(`editHistDay(${JSON.stringify(day)})`); a.eval(`histDraft.base="sweat-0001"`);
    await a.eval("saveHistEdit()"); for (let i = 0; i < 6; i++) await drain();
    const all = JSON.parse(a.eval("JSON.stringify(wearLog)"));
    check("edited: still one packed unit each", JSON.stringify(shirts(a)) === unit0
      && all.filter(r => r.itemId === "sweat-0001" && r.marked).length === 1 && all.length === 2, all);
    check("the history moves to the sweater", !("shirt-0001" in JSON.parse(a.eval("JSON.stringify(recentWorn())")))
      && a.eval(`recentWorn()["sweat-0001"]`) === 2);
    // B: deleting that day keeps the sweater in the laundry, as packed; undo restores it.
    await a.eval(`deleteHistDay(${JSON.stringify(day)})`); for (let i = 0; i < 6; i++) await drain();
    const sw = () => JSON.parse(a.eval("JSON.stringify(wearLog)")).filter(r => r.itemId === "sweat-0001");
    const sw0 = JSON.stringify(sw());
    check("deleted: the sweater came home packed, so it stays in, as packed", sw().length === 1 && sw()[0].marked, sw());
    check("and is not worn in the history", !JSON.parse(a.eval("JSON.stringify(recentWorn())"))["sweat-0001"]);
    await a.eval("undoHistDelete()"); for (let i = 0; i < 6; i++) await drain();
    check("undo: the day's history back, the unit unchanged", JSON.stringify(sw()) === sw0
      && a.eval(`recentWorn()["sweat-0001"]`) === 2, sw());
    // D: washed since the unpack: logging a trip day adds history only.
    a.eval(`for(const r of wearLog) if(r.itemId==="shirt-0001"){ r.washedAt=Date.now()-2000; r.driedAt=Date.now()-1000; }`);
    await a.eval("saveCloset()");   // washed and dry: released, its trip kept
    a.eval(`editHistDay(${JSON.stringify(day)})`); a.eval(`histDraft.base="shirt-0001"`);
    await a.eval("saveHistEdit()"); for (let i = 0; i < 6; i++) await drain();
    check("washed since: no laundry comes back", shirts(a).length === 0, shirts(a));
    check("but the history knows it was worn", a.eval(`recentWorn()["shirt-0001"]`) === 2);
    // A wear logged BEFORE the unpack was the unit; a delete keeps it as packed, same
    // time (its laundry deadline and wash record stay), and the undo makes it worn again.
    const b = await boot({"oa.closet": C2, "oa.trips": [trip("tb", iso(3), iso(1), one)],
      "oa.wearlog": [{itemId: "shirt-0001", wornAt: noonOf(day)}],
      "oa.outfitlog": [{day, occasion: null, temp: 5, peak: 5, rain: 0, wind: 0, picks: {base: "shirt-0001"}, chose: [], at: 1}]});
    const bs = () => JSON.parse(b.eval("JSON.stringify(wearLog)")).filter(r => r.itemId === "shirt-0001");
    check("worn before the unpack: that wear is the unit", bs().length === 1 && !bs()[0].marked, bs());
    b.eval("openHistory()");
    await b.eval(`deleteHistDay(${JSON.stringify(day)})`); for (let i = 0; i < 6; i++) await drain();
    check("deleted: kept as packed, same time", bs().length === 1 && bs()[0].marked && bs()[0].wornAt === noonOf(day), bs());
    await b.eval("undoHistDelete()"); for (let i = 0; i < 6; i++) await drain();
    check("undo: worn again, one unit", bs().length === 1 && !bs()[0].marked && bs()[0].wornAt === noonOf(day), bs());

    // A week-long trip: a wear from its first day leaves the unit's deadline alone.
    const c = await boot({"oa.closet": C2, "oa.wearlog": [], "oa.trips": [trip("tc", iso(7), iso(1), one)]});
    c.fetch = fetchStub; c.eval("state.lat=40.7; state.lon=-74.0; home=null");
    const T = Date.now() - 3600000;
    c.eval(`for(const w of wearLog) if(w.itemId==="shirt-0001"){ w.washedAt=${T}; }`);   // washed, drying
    c.eval(`lastWash={at:${T},loads:[laundry.loads[0].id],wears:wearLog.filter(w=>w.itemId==="shirt-0001").map(w=>({itemId:w.itemId,wornAt:w.wornAt,marked:true})),dry:false}`);
    const before = c.eval("JSON.stringify(wearLog)");
    c.eval("openHistory()"); c.document.getElementById("histAdd").click();
    const ci = c.document.getElementById("histAddDay"); ci.value = iso(7); ci.dispatchEvent(new c.Event("change"));
    c.eval(`histDraft={base:"shirt-0001"}`);
    await c.eval("saveHistEdit()"); for (let i = 0; i < 6; i++) await drain();
    check("the first day of a long trip: the unit is still held, unchanged", c.eval("JSON.stringify(wearLog)") === before
      && c.eval(`avail(closet.find(i=>i.id==="shirt-0001"))`) === 1, c.eval("JSON.stringify(wearLog)"));
    check("and undoing the wash still finds it", c.eval("unwashChanges()") === 1);

    // A garment that was not packed is not the suitcase's: it goes in as worn.
    a.eval(`wearDay(${JSON.stringify(day)},["chino-0001"])`);
    check("an unpacked garment on a trip day goes in as worn", JSON.parse(a.eval("JSON.stringify(wearLog)"))
      .filter(r => r.itemId === "chino-0001" && !r.marked).length === 1);
  }

  console.log("--- 7. after the unpack: counted once; advice that named it asked again ---");
  {
    const C2 = CLOSET.map(i => i.id === "shirt-0001" ? {...i, count: 2} : i);
    const one = [{id: "shirt-0001", qty: 1}];
    // Trip ended two days ago; three days ago logged by hand AFTER the unpack.
    const e = await boot({"oa.closet": C2, "oa.wearlog": [], "oa.trips": [trip("te", iso(3), iso(2), one)]});
    e.eval(`trips[0].unpacked||unpackTrips(); outfitLog=[{day:${JSON.stringify(iso(3))},occasion:null,temp:5,peak:5,rain:0,wind:0,
      picks:{base:"shirt-0001"},chose:["base"],at:1,hand:true}]; wearDay(${JSON.stringify(iso(3))},["shirt-0001"])`);
    check("the packed unit and the logged trip day count once, after the trip",
      e.eval(`dirtyOn("shirt-0001",${JSON.stringify(iso(1))})`) === 1, e.eval(`dirtyOn("shirt-0001",${JSON.stringify(iso(1))})`));
    check("so the other shirt is offered for yesterday", e.eval(`cleanOn(closet.find(i=>i.id==="shirt-0001"),${JSON.stringify(iso(1))},null)`) === true);
    check("on the trip day itself the wear still counts", e.eval(`dirtyOn("shirt-0001",${JSON.stringify(iso(2))})`) === 1);

    // Advice on screen names the one-off sweater; the trip ends while the app is away.
    const asked = [];
    const f = await boot({"oa.closet": CLOSET, "oa.wearlog": [], "oa.trips": [trip("tf", iso(2), iso(0), [{id: "sweat-0001", qty: 1}])]});
    f.fetch = async url => { asked.push(String(url)); return {ok: false, status: 503, json: async () => ({})}; };
    f.eval("state.lat=40.7; state.lon=-74.0; state.city=\"\"");
    f.eval(`lastRes={picks:{mid:"sweat-0001"},outfit:{},text:"",source:"llm",at:Date.now()}; lastOutfit={}; adviceWanted=true`);
    await f.eval(`prefSet(TODAY_KEY,JSON.stringify({day:todayISO(),weather:{},picks:{mid:"sweat-0001"}}))`);
    f.eval(`trips[0].end=${JSON.stringify(iso(1))}`);
    Object.defineProperty(f.document, "hidden", {configurable: true, get: () => false});
    f.document.dispatchEvent(new f.Event("visibilitychange"));
    for (let i = 0; i < 30; i++) await drain();
    await new Promise(r => setTimeout(r, 50));
    check("the advice naming it is taken down", f.eval("lastRes") === null || !JSON.stringify(f.eval("JSON.stringify(lastRes)")).includes("sweat-0001"));
    check("and its saved copy", (await f.eval(`prefGet(TODAY_KEY,"")`)) === "");
    check("and the advisor is asked again", asked.some(u => u.includes("open-meteo") || u.includes("/advice")), asked);
    // Advice that names nothing now held stays.
    const g2 = await boot({"oa.closet": CLOSET, "oa.wearlog": [], "oa.trips": []});
    g2.eval(`lastRes={picks:{bottoms:"chino-0001"}}`);
    check("advice naming nothing held stays", g2.eval("dropHeldAdvice()") === false && g2.eval("lastRes") !== null);
    g2.eval(`wearLog=[{itemId:"chino-0001",wornAt:Date.now()-1000}]; lastRes={picks:{bottoms:"chino-0001"}}`);
    g2.eval(`woreLogged={bottoms:"chino-0001"}; woreDay=todayISO()`);
    check("worn already: kept, it is what was worn", g2.eval("dropHeldAdvice()") === false);
  }

  console.log("--- 8. at launch: saved advice naming what was unpacked is asked again ---");
  {
    const WX = {lo: 2, hi: 8, desc: "Rain", rain: 90, wind: 5, code: 63, emoji: "x", swing: 6, feelsLo: 0,
      feelsHi: 6, morning: 3, midday: 6, evening: 5, isRain: true, isSnow: false, date: iso(0)};
    const asked = [];
    const h = new JSDOM(fs.readFileSync(HTML, "utf8"), {runScripts: "dangerously", url: "https://localhost/",
      pretendToBeVisual: true, beforeParse(win) {
        win.fetch = async url => { asked.push(String(url)); return {ok: false, status: 503, json: async () => ({})}; };
        const st = {"oa.closet": CLOSET, "oa.wearlog": [], "oa.city": "Princeton",
          "oa.trips": [trip("th", iso(3), iso(1), [{id: "sweat-0001", qty: 1}])],
          "oa.today": {day: iso(0), outfit: {mid: "black v-neck sweater"}, outfit_text: "x", picks: {mid: "sweat-0001"},
            closetUsed: true, weather: WX, occasion: "", style: "casual"}};
        for (const [k, v] of Object.entries(st)) win.localStorage.setItem(k, typeof v === "string" ? v : JSON.stringify(v));
      }}).window;
    await h.eval("appReady");
    for (let i = 0; i < 30; i++) await drain();
    await new Promise(r => setTimeout(r, 50));
    check("launch: the saved advice naming the sweater is gone", (h.localStorage.getItem("oa.today") || "") === "",
      h.localStorage.getItem("oa.today"));
    check("launch: the advisor is asked again", asked.some(u => /geocod|open-meteo|\/advice/.test(u)), asked);
  }

  console.log("--- 9. suitcase units carry their trip ---------------------------------");
  {
    const two = [{id: "tee-000001", qty: 2}];
    const d1 = iso(4), d2 = iso(3);
    // Two tees packed; the first day's wear logged BEFORE the unpack (a record).
    const j = await boot({"oa.closet": CLOSET, "oa.trips": [trip("tj", d1, iso(2), two)],
      "oa.wearlog": [{itemId: "tee-000001", wornAt: noonOf(d1)}],
      "oa.outfitlog": [{day: d1, occasion: null, temp: 5, peak: 5, rain: 0, wind: 0, picks: {inner: "tee-000001"}, chose: [], at: 1}]});
    const units = JSON.parse(j.eval("JSON.stringify(wearLog)"));
    check("the unpack's unit carries its trip", units.some(r => r.marked && r.trip === "tj"), units);
    j.eval("openHistory()");
    await j.eval(`deleteHistDay(${JSON.stringify(d1)})`); for (let i = 0; i < 6; i++) await drain();
    check("a deleted trip-day wear no longer counts on the next trip day",
      j.eval(`dirtyOn("tee-000001",${JSON.stringify(d2)})`) === 0, j.eval(`dirtyOn("tee-000001",${JSON.stringify(d2)})`));
    check("after the trip, both suitcase units count", j.eval(`dirtyOn("tee-000001",${JSON.stringify(iso(1))})`) === 2);
    // Added again (by hand): counted once on the next trip day, not twice.
    j.eval(`putEntry({day:${JSON.stringify(d1)},occasion:null,temp:5,peak:5,rain:0,wind:0,picks:{inner:"tee-000001"},chose:["inner"],at:2,hand:true});
      wearDay(${JSON.stringify(d1)},["tee-000001"])`);
    check("re-added: once on the next trip day", j.eval(`dirtyOn("tee-000001",${JSON.stringify(d2)})`) === 1,
      j.eval(`dirtyOn("tee-000001",${JSON.stringify(d2)})`));
    check("and still two after the trip", j.eval(`dirtyOn("tee-000001",${JSON.stringify(iso(1))})`) === 2);
    check("so one tee is offered on the next trip day", j.eval(`cleanOn(closet.find(i=>i.id==="tee-000001"),${JSON.stringify(d2)},trips[0])`) === true);

    // A trip ended past the wash window: unpacked with no units; its wears still count.
    const k = await boot({"oa.closet": CLOSET, "oa.wearlog": [], "oa.trips": [trip("tk", iso(12), iso(10), [{id: "shirt-0001", qty: 1}, {id: "sweat-0001", qty: 1}])]});
    check("old trip: marked, no units", JSON.parse(k.localStorage.getItem("oa.trips"))[0].unpacked === true && k.eval("wearLog.length") === 0);
    k.eval(`washedSince=Date.now()-60*86400000; putEntry({day:${JSON.stringify(iso(11))},occasion:null,temp:5,peak:5,rain:0,wind:0,
      picks:{base:"shirt-0001"},chose:["base"],at:2,hand:true}); wearDay(${JSON.stringify(iso(11))},["shirt-0001"])`);
    check("a wear logged for it goes through the laundry as usual",
      JSON.parse(k.eval("JSON.stringify([...wearLog,...washedLog])")).some(r => r.itemId === "shirt-0001" && !r.marked));
    // A day logged with no laundry record at all (as before this build): still counted.
    k.eval(`putEntry({day:${JSON.stringify(iso(12))},occasion:null,temp:5,peak:5,rain:0,wind:0,
      picks:{mid:"sweat-0001"},chose:["mid"],at:3,hand:true})`);
    check("a recordless trip day of an old trip still counts after it", k.eval(`dirtyOn("sweat-0001",${JSON.stringify(iso(9))})`) === 1,
      k.eval(`dirtyOn("sweat-0001",${JSON.stringify(iso(9))})`));
    check("and the shirt is dirty two days later", k.eval(`dirtyOn("shirt-0001",${JSON.stringify(iso(9))})`) === 1,
      k.eval(`dirtyOn("shirt-0001",${JSON.stringify(iso(9))})`));
  }

  console.log("--- 10. only the unpack's own units are kept; a pending request is dropped ---");
  {
    // Old trip (no units). A wear on its first day, washed during the trip, is deleted:
    // it was never a suitcase unit, so it simply goes.
    const tp = [{id: "shirt-0001", qty: 1}];
    const m = await boot({"oa.closet": CLOSET, "oa.wearlog": [], "oa.trips": [trip("tm", iso(12), iso(10), tp)],
      "oa.washed": [{itemId: "shirt-0001", wornAt: noonOf(iso(12)), freeAt: noonOf(iso(11))}],
      "oa.outfitlog": [{day: iso(12), occasion: null, temp: 5, peak: 5, rain: 0, wind: 0, picks: {base: "shirt-0001"}, chose: [], at: 1}]});
    m.eval("washedSince=Date.now()-60*86400000");
    m.eval("openHistory()");
    await m.eval(`deleteHistDay(${JSON.stringify(iso(12))})`); for (let i = 0; i < 6; i++) await drain();
    check("a wear that was never a suitcase unit is not kept as one",
      !JSON.parse(m.eval("JSON.stringify([...wearLog,...washedLog])")).some(r => r.itemId === "shirt-0001"),
      m.eval("JSON.stringify([...wearLog,...washedLog])"));
    m.eval(`putEntry({day:${JSON.stringify(iso(10))},occasion:null,temp:5,peak:5,rain:0,wind:0,picks:{base:"shirt-0001"},chose:["base"],at:2,hand:true});
      wearDay(${JSON.stringify(iso(10))},["shirt-0001"])`);
    check("so the trip's last day logged after is dirty the next day", m.eval(`dirtyOn("shirt-0001",${JSON.stringify(iso(9))})`) === 1,
      m.eval(`dirtyOn("shirt-0001",${JSON.stringify(iso(9))})`));
    // The unpack tags the trip's own held wears.
    const q = await boot({"oa.closet": CLOSET, "oa.trips": [trip("tq", iso(3), iso(1), tp)],
      "oa.wearlog": [{itemId: "shirt-0001", wornAt: noonOf(iso(2))}]});
    check("a held trip wear is tagged as the trip's unit, still worn",
      JSON.parse(q.eval("JSON.stringify(wearLog)")).some(r => r.trip === "tq" && !r.marked));
    check("and still counts on the trip's later days", q.eval(`dirtyOn("shirt-0001",${JSON.stringify(iso(1))})`) === 1);
    // A request out when the unpack runs is superseded.
    const p = await boot({"oa.closet": CLOSET, "oa.wearlog": [], "oa.trips": [trip("tp", iso(2), iso(0), tp)]});
    const askedP = [];
    p.fetch = async url => { askedP.push(String(url)); return new Promise(() => {}); };   // never answers
    // A card that still fits stays up (it names nothing unpacked): the request must restart anyway.
    p.eval(`state.lat=40.7; state.lon=-74.0; state.city=""; lastRes={picks:{bottoms:"chino-0001"}}; runSeq=5; runPending=5;
      trips[0].end=${JSON.stringify(iso(1))}`);
    await p.eval("unpackAndSave()");
    for (let i = 0; i < 10; i++) await drain();
    check("a pending request is superseded", p.eval("runSeq") > 5 && p.eval("runPending") !== 5, [p.eval("runSeq"), p.eval("runPending")]);
    check("and a new one is started, though the card still fits", askedP.some(u => /open-meteo|\/advice/.test(u)), askedP);
    const p2 = await boot({"oa.closet": CLOSET, "oa.wearlog": [], "oa.trips": [trip("tp2", iso(2), iso(0), tp)]});
    p2.eval(`runSeq=5; runPending=0; trips[0].end=${JSON.stringify(iso(1))}`);
    await p2.eval("unpackAndSave()");
    check("with none pending, nothing is superseded", p2.eval("runSeq") === 5);
    // The unpack adds nothing (all held already): a pending request stands.
    const p3 = await boot({"oa.closet": CLOSET, "oa.trips": [trip("tp3", iso(2), iso(0), tp)],
      "oa.wearlog": [{itemId: "shirt-0001", wornAt: noonOf(iso(1))}]});
    p3.eval(`runSeq=5; runPending=5; trips[0].end=${JSON.stringify(iso(1))}`);
    const a3 = await p3.eval("unpackAndSave()");
    check("nothing added: a pending request stands", a3 === false && p3.eval("runSeq") === 5 && p3.eval("runPending") === 5);
  }

  console.log("--- 11. a kept unit keeps its wash undo --------------------------------");
  {
    // Washed on the trip, still drying at the unpack; its wash record has no trip tag.
    const T = Date.now() - 3600000, d = iso(2);
    const r = await boot({"oa.closet": CLOSET, "oa.trips": [trip("tr", iso(3), iso(1), [{id: "shirt-0001", qty: 1}])],
      "oa.wearlog": [{itemId: "shirt-0001", wornAt: noonOf(d), washedAt: T}],
      "oa.outfitlog": [{day: d, occasion: null, temp: 5, peak: 5, rain: 0, wind: 0, picks: {base: "shirt-0001"}, chose: [], at: 1}]});
    r.eval(`lastWash={at:${T},loads:[laundry.loads[0].id],wears:[{itemId:"shirt-0001",wornAt:${noonOf(d)}}],dry:false}`);
    check("drying at the unpack, its wash can be undone", r.eval("unwashChanges()") === 1);
    r.eval("openHistory()");
    await r.eval(`deleteHistDay(${JSON.stringify(d)})`); for (let i = 0; i < 6; i++) await drain();
    check("deleted: the unit is kept as packed", JSON.parse(r.eval("JSON.stringify(wearLog)")).some(w => w.itemId === "shirt-0001" && w.marked));
    check("and its wash can still be undone", r.eval("unwashChanges()") === 1, r.eval("JSON.stringify(lastWash)"));
    await r.eval("undoHistDelete()"); for (let i = 0; i < 6; i++) await drain();
    check("undo of the delete: one record in the wash undo, as worn",
      r.eval("lastWash.wears.length") === 1 && !r.eval("lastWash.wears[0].marked"), r.eval("JSON.stringify(lastWash)"));
  }

  console.log("--- 12. hand-marked laundry stays as it was; the wash undo keeps the tag ---");
  {
    // The only shirt marked dirty by hand two days ago, on the trip.
    const s1 = await boot({"oa.closet": CLOSET, "oa.trips": [trip("ts", iso(3), iso(1), [{id: "shirt-0001", qty: 1}])],
      "oa.wearlog": [{itemId: "shirt-0001", wornAt: noonOf(iso(2)), marked: true}]});
    const recs = JSON.parse(s1.eval("JSON.stringify(wearLog)")).filter(r => r.itemId === "shirt-0001");
    check("a unit marked by hand is not tagged as the trip's", recs.length === 1 && !recs[0].trip, recs);
    check("so it still counts on the trip's later days", s1.eval(`dirtyOn("shirt-0001",${JSON.stringify(iso(1))})`) === 1);
    // Washed on the trip, drying at the unpack: the wash record gets the tag, saved.
    const T = Date.now() - 3600000, d = iso(2);
    const s2 = await boot({"oa.closet": CLOSET, "oa.trips": [trip("tw", iso(3), iso(1), [{id: "shirt-0001", qty: 1}])],
      "oa.wearlog": [{itemId: "shirt-0001", wornAt: noonOf(d), washedAt: T}],
      "oa.lastWash": {at: T, loads: ["dark"], wears: [{itemId: "shirt-0001", wornAt: noonOf(d)}], dry: false}});
    check("the wash record of a tagged unit is tagged", s2.eval("lastWash&&lastWash.wears[0].trip") === "tw",
      s2.eval("JSON.stringify(lastWash)"));
    check("and saved so", (JSON.parse(s2.localStorage.getItem("oa.lastWash")) || {wears: [{}]}).wears[0].trip === "tw");
  }

  console.log("--- 13. an old entry edited on an unpacked trip still counts -----------");
  {
    const d1 = iso(3), d2 = iso(2);
    // History began after the trip's first day (as after an upgrade); the entry is not by hand.
    const u = await boot({"oa.closet": CLOSET, "oa.wearlog": [], "oa.trips": [trip("tu", d1, iso(1), [{id: "shirt-0001", qty: 1}])],
      "oa.outfitlog": [{day: d1, occasion: null, temp: 5, peak: 5, rain: 0, wind: 0, picks: {base: "chino-0001"}, chose: [], at: 1}]});
    u.eval("washedSince=Date.now()-86400000");
    u.eval(`editHistDay(${JSON.stringify(d1)})`); u.eval(`histDraft.base="shirt-0001"`);
    await u.eval("saveHistEdit()"); for (let i = 0; i < 6; i++) await drain();
    check("edited to the packed shirt: dirty the next trip day", u.eval(`dirtyOn("shirt-0001",${JSON.stringify(d2)})`) === 1,
      u.eval(`dirtyOn("shirt-0001",${JSON.stringify(d2)})`));
    check("and counted once after the trip", u.eval(`dirtyOn("shirt-0001",${JSON.stringify(iso(0))})`) === 1);
    check("the entry records the history-only wear, on disk", (JSON.parse(u.localStorage.getItem("oa.outfitlog"))
      .find(e => e.day === d1) || {}).packed?.includes("shirt-0001"), u.localStorage.getItem("oa.outfitlog"));
  }

  console.log("--- 14. an old trip's ordinary entries are not made evidence by the unpack ---");
  {
    // A 12-day-old ordinary wear on a trip that ended 10 days ago; history from before is unknown.
    const v = await boot({"oa.closet": CLOSET, "oa.wearlog": [], "oa.trips": [trip("tv", iso(12), iso(10), [{id: "shirt-0001", qty: 1}])],
      "oa.outfitlog": [{day: iso(12), occasion: null, temp: 5, peak: 5, rain: 0, wind: 0, picks: {base: "shirt-0001"}, chose: [], at: 1}]});
    v.eval("washedSince=Date.now()-3600000");
    check("unpacking alone does not make it dirty later", v.eval(`dirtyOn("shirt-0001",${JSON.stringify(iso(11))})`) === 0,
      v.eval(`dirtyOn("shirt-0001",${JSON.stringify(iso(11))})`));
  }

  console.log(`\n${passed} passed, ${failed} failed`);
  process.exit(failed ? 1 : 0);
})().catch(e => { console.error(e); process.exit(1); });
