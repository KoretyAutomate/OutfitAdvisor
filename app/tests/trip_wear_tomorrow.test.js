/**
 * trip_wear_tomorrow.test.js — on a trip, the outfit they picked and saved themselves
 * leaves tomorrow's advice dressing from the suitcase, without what they wore (user,
 * 2026-12-28: "make sure that tomorrow will be picked based on what I brought excluding
 * for what I wore").
 *
 * The whole path, as the phone runs it: "I wore something else" -> saveWore() -> the
 * next morning's closetPayload() (the app's own request) and the push snapshot the 05:00
 * worker reads. trips_math.test.js pins the pieces (suitcase only; a wear consumes from
 * it); this pins them together through the save they actually used. Fictional data.
 *
 * Loads the REAL app/www/index.html in jsdom. Run: npm test
 */
const fs = require("fs");
const path = require("path");
const { JSDOM } = require("jsdom");

const HTML = path.join(__dirname, "..", "www", "index.html");
const DAY = 86400000;
let passed = 0, failed = 0;
const check = (name, cond, detail = "") => {
  if (cond) { passed++; console.log(`[PASS] ${name}`); }
  else { failed++; console.log(`[FAIL] ${name}  ${JSON.stringify(detail)}`); }
};
const iso = (t) => {
  const d = new Date(t);
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
};

const item = (id, category, group, type, count = 1) => ({id, label: id, category, group, type, colors: ["navy"],
  warmth: 3, formality: [], waterproof: false, count});
const CLOSET = [
  item("oxford", "base", "tops", "shirt"),          // worn today, one packed
  item("polo", "base", "tops", "polo"),
  item("tee", "base", "tops", "t_shirt", 3),        // three owned, two packed
  item("knit", "mid", "knitwear", "sweater"),        // worn today
  item("cardigan", "mid", "knitwear", "cardigan"),
  item("chinos", "bottoms", "bottoms", "chinos"),    // worn today
  item("wool", "bottoms", "bottoms", "trousers"),
  item("duffle", "outer", "outerwear", "coat"),      // worn today, never washed
  item("chukka", "footwear", "footwear", "boots"),   // worn today, never washed
  item("blazer", "mid", "outerwear", "blazer"),      // left at home
  item("loafers", "footwear", "footwear", "loafers"),// left at home
  item("henley", "base", "tops", "t_shirt"),        // left at home, in the wash there
];
const PACKED = [["oxford", 1], ["polo", 1], ["tee", 2], ["knit", 1], ["cardigan", 1], ["chinos", 1], ["wool", 1],
  ["duffle", 1], ["chukka", 1]];

(async () => {
  const w = new JSDOM(fs.readFileSync(HTML, "utf8"), {
    runScripts: "dangerously", url: "https://localhost/", pretendToBeVisual: true,
  }).window;
  await w.eval("appReady");
  const ev = (code) => w.eval(code);
  const evj = (expr) => JSON.parse(w.eval(`JSON.stringify(${expr})`));
  const now = Date.now();
  ev(`closet=${JSON.stringify(CLOSET)}; wearLog=[{itemId:"henley",wornAt:${now - DAY}}]; lastWorn={}; lastRes=null;
      trips=[{id:"trp-1",start:"${iso(now)}",end:"${iso(now + 2 * DAY)}",lat:0,lon:0,place:"Somewhere",
              type:"business",styles:["smart"],notifyDays:2,packedAt:${now - DAY},
              packed:${JSON.stringify(PACKED.map(([id, qty]) => ({id, qty})))}}];`);
  check("the trip is under way", ev("!!tripInProgress()"));

  // Today: their own outfit, saved through "I wore something else".
  ev("openWoreSheet()");
  await ev(`woreDraft={base:"oxford",mid:"knit",bottoms:"chinos",outer:"duffle",footwear:"chukka"}; saveWore()`);
  check("today's outfit is logged as worn", ["oxford", "knit", "chinos"].every(id => ev(`activeWears("${id}")`) === 1),
    evj("wearLog"));

  // Tomorrow at 05:00, when the push fires.
  const tomorrow = new Date(now + DAY); tomorrow.setHours(5, 0, 0, 0);
  const realNow = w.Date.now;
  w.Date.now = () => tomorrow.getTime();
  const ids = evj("closetPayload().map(i=>i.id)").sort();
  check("tomorrow: only the suitcase, without what was worn and washes",
    JSON.stringify(ids) === JSON.stringify(["cardigan", "chukka", "duffle", "polo", "tee", "wool"]), ids);
  check("…the tees as packed, two of the three owned",
    evj("closetPayload().find(i=>i.id==='tee')").availableCount === 2, evj("closetPayload()"));
  // The one coat and one pair of shoes come back (they are never washed), but are
  // marked as worn yesterday, so the advisor reaches for another where it can.
  const recent = evj("recentWorn()");
  check("tomorrow's request says the coat and boots were worn yesterday", recent.duffle === 1 && recent.chukka === 1,
    recent);

  await ev("savePushPayload()");
  const snap = JSON.parse(await ev(`prefGet("oa.pushPayload","{}")`));
  const sent = snap.closet.map(i => i.id).sort();
  check("the morning push dresses from the same suitcase", snap.onTrip === true &&
    JSON.stringify(sent) === JSON.stringify(ids), sent);
  const pending = Object.fromEntries(snap.pending.map(i => [i.id, i.freeAt]));
  check("what was worn waits in the laundry past tomorrow morning",
    ["oxford", "knit", "chinos"].every(id => pending[id] && Math.min(...pending[id]) > tomorrow.getTime()), pending);
  check("nothing left at home reaches the push", ![...sent, ...Object.keys(pending)].some(id =>
    ["blazer", "loafers", "henley"].includes(id)), [sent, Object.keys(pending)]);
  w.Date.now = realNow;

  console.log(`\n${passed} passed, ${failed} failed`);
  process.exit(failed ? 1 : 0);
})().catch(e => { console.error(e); process.exit(1); });
