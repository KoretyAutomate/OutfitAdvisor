/**
 * trip_packed_overview.test.js — the trip card shows what is packed as the closet does
 * (user, 2026-12-28: "Can we make this trip section show what's packed in an overview
 * style like we have in closet?"): the closet's tiles in its folders' order and names,
 * the packed count, and on the trip what is still clean. Fictional data.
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
const iso = (days) => {
  const d = new Date(); d.setDate(d.getDate() + days);
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
};
const item = (id, label, category, group, type, count = 1) => ({id, label, category, group, type, colors: ["navy"],
  warmth: 3, formality: [], waterproof: false, count});
const CLOSET = [
  item("knit", "grey crew-neck sweater", "mid", "knitwear", "sweater"),
  item("tee", "white t-shirt", "base", "tops", "t_shirt", 3),
  item("oxford", "navy button-up shirt", "base", "tops", "shirt"),
  item("chinos", "navy chinos", "bottoms", "bottoms", "chinos"),
  item("duffle", "grey duffle coat", "outer", "outerwear", "coat"),
  item("blazer", "charcoal blazer", "mid", "outerwear", "blazer"),   // left at home
];

(async () => {
  const w = new JSDOM(fs.readFileSync(HTML, "utf8"), {
    runScripts: "dangerously", url: "https://localhost/", pretendToBeVisual: true,
  }).window;
  await w.eval("appReady");
  const ev = (code) => w.eval(code);
  const packed = [{id: "knit", qty: 1}, {id: "tee", qty: 2}, {id: "oxford", qty: 1}, {id: "chinos", qty: 1},
    {id: "duffle", qty: 1}, {id: "gone", qty: 1}];
  ev(`closet=${JSON.stringify(CLOSET)}; wearLog=[{itemId:"oxford",wornAt:Date.now()-3600000}];
      trips=[{id:"trp-1",start:"${iso(0)}",end:"${iso(2)}",place:"Somewhere",type:"business",styles:["smart"],
              packed:${JSON.stringify(packed)}},
             {id:"trp-2",start:"${iso(20)}",end:"${iso(22)}",place:"Later",type:"vacation",styles:["casual"],packed:[]}];
      renderTrips();`);
  const doc = w.document;
  const card = doc.querySelector('[data-trip="trp-1"]');
  const heads = [...card.querySelectorAll(".tripPacked .subHead .st")].map(e => e.textContent);
  check("packed items are grouped in the closet's folder order and names",
    JSON.stringify(heads) === JSON.stringify(["Base layer", "Mid layer", "Outer layer", "Bottoms"]), heads);
  const tiles = [...card.querySelectorAll(".tripPacked .item[data-pk]")];
  check("one tile per packed garment still in the closet, none left at home",
    JSON.stringify(tiles.map(t => t.dataset.pk)) === JSON.stringify(["tee", "oxford", "knit", "duffle", "chinos"]),
    tiles.map(t => t.dataset.pk));
  const tile = (id) => card.querySelector(`.tripPacked .item[data-pk="${id}"]`);
  check("each tile is named", tile("knit").querySelector(".nm").textContent === "grey crew-neck sweater");
  check("two of a kind packed show their count", tile("tee").querySelector(".cnt").textContent === "2/2",
    tile("tee").innerHTML);
  check("one of a kind shows no count", !tile("chinos").querySelector(".cnt"));
  check("worn on the trip: none clean, marked for the wash and dimmed",
    tile("oxford").querySelector(".cnt").textContent === "0/1" && /wash/.test(tile("oxford").textContent) &&
    tile("oxford").classList.contains("out"), tile("oxford").outerHTML);
  check("the group's count is its garments", card.querySelector(".tripPacked .subHead .sc").textContent === "2");
  check("a trip with nothing packed shows no overview",
    !doc.querySelector('[data-trip="trp-2"] .tripPacked') &&
    /tap for your packing list/.test(doc.querySelector('[data-trip="trp-2"]').textContent));

  // Washed and drying says so, as the closet does (Codex review).
  ev(`wearLog=[{itemId:"oxford",wornAt:Date.now()-7200000,washedAt:Date.now()-3600000}]; laundry.dryHours=12;
      renderTrips();`);
  const drying = doc.querySelector('[data-trip="trp-1"] .tripPacked .item[data-pk="oxford"]');
  check("washed and not yet dry reads 'drying', not 'wash'", /drying/.test(drying.textContent) &&
    !/\bwash\b/.test(drying.textContent), drying.outerHTML);

  // Logging a wear redraws the card through the closet's own save (Codex review).
  ev(`wearLog=[]; renderTrips();`);
  check("clean again", !doc.querySelector('[data-trip="trp-1"] .item[data-pk="knit"] .dirty'));
  ev(`logWear("knit")`);
  await ev("saveCloset()");
  const knit = doc.querySelector('[data-trip="trp-1"] .tripPacked .item[data-pk="knit"]');
  check("a wear saved shows on the card without reopening it", /wash/.test(knit.textContent) &&
    knit.classList.contains("out"), knit.outerHTML);

  // Before leaving, a wear at home is not the suitcase's: the count is what was packed.
  ev(`wearLog=[{itemId:"oxford",wornAt:Date.now()-3600000}];`);
  ev(`trips[0].start="${iso(1)}"; renderTrips();`);
  const before = doc.querySelector('[data-trip="trp-1"] .tripPacked .item[data-pk="oxford"]');
  check("before the trip, the tile shows what was packed", !before.querySelector(".cnt") &&
    !/wash/.test(before.textContent), before.outerHTML);

  console.log(`\n${passed} passed, ${failed} failed`);
  process.exit(failed ? 1 : 0);
})().catch(e => { console.error(e); process.exit(1); });
