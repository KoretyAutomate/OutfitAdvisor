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
 *   - it runs at launch, and on coming back to the foreground after midnight.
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

  console.log(`\n${passed} passed, ${failed} failed`);
  process.exit(failed ? 1 : 0);
})().catch(e => { console.error(e); process.exit(1); });
