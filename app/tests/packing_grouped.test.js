/**
 * packing_grouped.test.js — the packing checklist grouped as the closet is (user,
 * 2026-12-29: "These are difficult to select. We should group them the same way as
 * closet."). Pinned: both lists are grouped by the closet's layers, in its order,
 * named and counted as it does; every garment appears once, under its own layer;
 * ticks and how-many boxes still save.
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
const g = (id, label, category, group, type, count = 1) => ({id, label, category, group, type, roles: [category],
  colors: ["navy"], warmth: 2, formality: ["casual"], waterproof: false, count});
const CLOSET = [
  g("polo-00001", "navy long-sleeve polo", "base", "tops", "polo"),
  g("inner-0001", "grey v-neck inner", "inner", "tops", "undershirt", 3),
  g("coat-00001", "grey duffle coat", "outer", "outerwear", "coat"),
  g("scarf-0001", "navy pinstripe scarf", "neck", "accessories", "scarf"),
  g("knit-00001", "navy v-neck sweater", "mid", "knitwear", "sweater"),
  g("shirt-0001", "white mandarin collar shirt", "base", "tops", "shirt"),
  g("inner-0002", "white v-neck inner", "inner", "tops", "undershirt", 2),
  g("pants-0001", "beige drawstring pants", "bottoms", "bottoms", "pants"),
  g("shoe-00001", "white leather sneakers", "footwear", "footwear", "sneakers"),
  g("belt-00001", "brown leather belt", "belt", "accessories", "belt"),
];
const PACK = [{id: "inner-0001", qty: 2, why: "Grey inner"}, {id: "knit-00001", qty: 1, why: "for travel"},
  {id: "shoe-00001", qty: 1, why: "for travel"}, {id: "coat-00001", qty: 1, why: "for travel"},
  {id: "scarf-0001", qty: 1, why: "warmth"}, {id: "polo-00001", qty: 1, why: "for travel"},
  {id: "pants-0001", qty: 1, why: "for travel"}];

(async () => {
  const w = new JSDOM(fs.readFileSync(HTML, "utf8"), {
    runScripts: "dangerously", url: "https://localhost/", pretendToBeVisual: true}).window;
  await w.eval("appReady");
  const ev = s => w.eval(s);
  const doc = w.document;
  await ev(`closet=${JSON.stringify(CLOSET)}; wearLog=[]; saveCloset()`);
  ev(`trips=[{id:"trp-1",title:"Away",start:isoAdd(todayISO(),1),end:isoAdd(todayISO(),3),lat:35.6,lon:139.7}]`);
  ev(`renderSuitcase(trips[0],${JSON.stringify(PACK)})`);
  const cats = sel => [...doc.querySelectorAll(`${sel} .pkCat`)].map(c => c.dataset.cat);
  const heads = sel => [...doc.querySelectorAll(`${sel} .pkCat .subHead .st`)].map(x => x.textContent);
  const ids = (sel, cat) => [...doc.querySelectorAll(`${sel} .pkCat[data-cat="${cat}"] .pkChk`)].map(c => c.dataset.id);

  check("the list is grouped in the closet's order", JSON.stringify(cats("#pkList")) ===
    JSON.stringify(["inner", "mid", "outer", "bottoms", "footwear", "neck", "base"].sort((a, b) =>
      ev("CATS").indexOf(a) - ev("CATS").indexOf(b))), cats("#pkList"));
  check("named as the closet names them", heads("#pkList")[0] === "Inner layer"
    && heads("#pkList").includes("Scarf / tie"), heads("#pkList"));
  check("each under its own layer", JSON.stringify(ids("#pkList", "base")) === '["polo-00001"]'
    && JSON.stringify(ids("#pkList", "neck")) === '["scarf-0001"]');
  check("counted", doc.querySelector('#pkList .pkCat[data-cat="inner"] .sc').textContent === "1");
  check("Also with me is grouped too", JSON.stringify(cats("#pkMore")) === '["inner","base","belt"]', cats("#pkMore"));
  check("and counts its own", doc.querySelector('#pkMore .pkCat[data-cat="base"] .sc').textContent === "1");
  check("its heading stays", /Also with me/.test(doc.getElementById("pkMore").textContent));
  const all = [...doc.querySelectorAll("#packWrap .pkChk")].map(c => c.dataset.id);
  check("every garment once", all.length === CLOSET.length && new Set(all).size === CLOSET.length, all);
  check("the server's list ticked, the rest not",
    [...doc.querySelectorAll("#pkList .pkChk")].every(c => c.checked)
    && [...doc.querySelectorAll("#pkMore .pkChk")].every(c => !c.checked));
  const qty = doc.querySelector('#pkList .pkChk[data-id="inner-0001"]').closest("label").querySelector(".pkQty");
  check("how many still shown for a multiple", qty && qty.value === "2");

  // Saving still reads every tick, wherever it sits.
  doc.querySelector('#pkMore .pkChk[data-id="belt-00001"]').checked = true;
  doc.querySelector('#pkList .pkChk[data-id="polo-00001"]').checked = false;
  await doc.getElementById("pkPacked").onclick(); for (let i = 0; i < 5; i++) await new Promise(r => setTimeout(r, 0));
  const packed = JSON.parse(ev("JSON.stringify(trips[0].packed||[])")).map(p => p.id).sort();
  check("Packed it saves the ticks from both groups", packed.includes("belt-00001") && !packed.includes("polo-00001")
    && packed.includes("inner-0001") && packed.length === 7, packed);

  console.log(`\n${passed} passed, ${failed} failed`);
  process.exit(failed ? 1 : 0);
})().catch(e => { console.error(e); process.exit(1); });
