/**
 * brand_rules.test.js — a rule can name a brand (user, 2027-01-01).
 *
 *   "I want no D/him T-shirt under Joseph's sweaters. There will be many
 *    individual cases like this in real life."
 *
 * The phone's half: it sends the closet's brand names with the sentence, so the
 * parser reads "D/him" as a maker, and it flags the rule that sentence was saved as
 * before — a tee in the inner slot, where only underwear is — so Fix can read it
 * again. Loads the REAL app/www/index.html in jsdom. Brands other than the user's
 * quoted sentence are fictional.
 *
 * Run: npm test   (or: node tests/brand_rules.test.js)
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

/* What the phone stored for the sentence on 2027-01-01. */
const SAVED = {kind:"avoid_pair", a:{type:"t_shirt", role:"inner", color:"dark"},
  b:{type:"sweater", role:"mid"}, restated:"Do not wear dark t-shirts under sweaters",
  text:"No D/him T-shirt under Joseph's sweaters", id:"rl-saved"};

(async () => {
  const w = new JSDOM(fs.readFileSync(HTML, "utf8"), {
    runScripts: "dangerously", url: "https://localhost/", pretendToBeVisual: true,
  }).window;
  await w.eval("appReady");
  const dead = (r) => w.eval(`ruleIsDead(${JSON.stringify(r)})`);

  console.log("\n--- 1. a garment in a slot it is never in ----------------------------");
  check("the rule saved on 2027-01-01 is flagged", dead(SAVED) === true);
  check("a group other than underwear in inner is flagged",
    dead({kind:"avoid_item", a:{group:"tops", role:"inner"}}) === true);
  check("an undershirt in inner is fine",
    dead({kind:"avoid_pair", a:{type:"undershirt", role:"inner"}, b:{type:"t_shirt", role:"base"}}) === false);
  check("a thermal in inner is fine",
    dead({kind:"avoid_item", a:{type:"thermal", role:"inner"}}) === false);
  check("the fixed parse is fine",
    dead({kind:"avoid_pair", a:{type:"t_shirt", role:"base", brand:"d/him"},
          b:{type:"sweater", role:"mid", brand:"joseph"}}) === false);

  console.log("\n--- 2. the closet's brands go with the sentence -----------------------");
  w.eval(`closet.length=0; closet.push(
    {id:"a",label:"Crew tee",brand:"D/him"},{id:"b",label:"Merino crew",brand:"Joseph"},
    {id:"c",label:"Tee",brand:"joseph"},{id:"d",label:"Jeans",brand:""},{id:"e",label:"Socks"})`);
  const brands = w.eval("closetBrands()");
  check("each maker once, spelled as the closet has it",
    JSON.stringify(brands) === JSON.stringify(["D/him", "Joseph"]), brands);

  const bodies = [];
  w.fetch = async (url, opt) => { bodies.push(JSON.parse(opt.body));
    return {ok:true, status:200, json:async()=>({kind:"avoid_item", a:{type:"sweater", brand:"joseph"}, restated:"x"})}; };
  w.eval(`state.baseUrl="http://advisor.test"`);
  await w.eval(`ruleFromText("No Joseph sweaters")`);
  check("adding a rule sends the brands", bodies[0] && JSON.stringify(bodies[0].brands) === JSON.stringify(["D/him", "Joseph"]), bodies[0]);
  check("and the brand the server returned is kept on the rule",
    w.eval(`userRules[userRules.length-1].a.brand`) === "joseph");
  w.eval(`userRules.push(${JSON.stringify(SAVED)})`);
  await w.eval(`refreshRule(userRules.length-1)`);
  check("Fix sends the brands too", bodies[1] && JSON.stringify(bodies[1].brands) === JSON.stringify(["D/him", "Joseph"]), bodies[1]);

  console.log("\n--- 3. every garment is sent with its maker ---------------------------");
  check("the advice payload carries the brand", w.eval(`itemMeta(closet[0]).brand`) === "D/him");
  check("a garment with no brand sends none", w.eval(`"brand" in itemMeta(closet[3])`) === false);
  check("the owned-closet payload carries it too",
    w.eval(`closetOwned().find(x=>x.id==="b").brand`) === "Joseph");

  console.log("\n--- 4. the phone's own matcher reads the brand --------------------------");
  w.eval(`userRules.length=0; userRules.push({kind:"avoid_item", a:{type:"sweater", brand:"joseph"}})`);
  const banned = (it) => w.eval(`bannedOutright(${JSON.stringify(it)})`);
  check("a Joseph sweater is banned", banned({type:"sweater", group:"tops", brand:"Joseph", label:"Crew"}) === true);
  check("another maker's sweater is not", banned({type:"sweater", group:"tops", brand:"Northfold", label:"Crew"}) === false);
  check("Josephine is not Joseph", banned({type:"sweater", group:"tops", label:"Josephine crew"}) === false);
  check("an unbranded Joseph sweater is found by name", banned({type:"sweater", group:"tops", label:"Joseph merino"}) === true);
  w.eval(`userRules.length=0; userRules.push({kind:"avoid_item", a:{brand:"ユニクロ"}})`);
  check("a brand-only ban matches that maker", banned({type:"t_shirt", group:"tops", label:"ユニクロのTシャツ"}) === true);
  check("and nothing else", banned({type:"t_shirt", group:"tops", label:"無印良品のTシャツ"}) === false);
  w.eval(`userRules.length=0; userRules.push({kind:"avoid_item", a:{type:"jeans", brand:"levi"}})`);
  check("Levis and levi are one maker", banned({type:"jeans", group:"bottoms", brand:"Levis", label:"Jeans"}) === true);

  w.eval(`userRules.length=0; userRules.push({kind:"avoid_item", a:{brand:"d/him"}})`);
  check("a Latin brand next to Japanese is found", banned({type:"t_shirt", group:"tops", label:"D/himのTシャツ"}) === true);

  w.eval(`userRules.length=0; userRules.push({kind:"avoid_item", a:{brand:"h&m"}})`);
  check("a spaced spelling of a brand is found", banned({type:"t_shirt", group:"tops", label:"H & M cotton tee"}) === true);

  w.eval(`userRules.length=0; userRules.push({kind:"avoid_item", a:{brand:"d/him"}})`);
  check("a brand joined by punctuation is found", banned({type:"t_shirt", group:"tops", label:"D/him-T-shirt"}) === true);
  check("but not inside another word", banned({type:"t_shirt", group:"tops", label:"ND/him-tee"}) === false);

  w.eval(`userRules.length=0; userRules.push({kind:"avoid_item", a:{brand:"ポールスミス"}})`);
  check("a middle dot in the closet's brand is punctuation", banned({type:"t_shirt", group:"tops", brand:"ポール・スミス", label:"Tee"}) === true);

  console.log(`\n${passed} passed, ${failed} failed`);
  process.exit(failed ? 1 : 0);
})().catch((e) => { console.error(e); process.exit(1); });
