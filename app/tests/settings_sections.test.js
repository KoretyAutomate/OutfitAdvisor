/**
 * settings_sections.test.js — Settings, one topic at a time (user, 2026-12-02: "setting
 * is busy and difficult to navigate. Can we make it topic by topic listing or make it
 * collapsible and expandable per topic?").
 *
 * Pinned:
 *   - every topic is its own collapsible section, closed when the sheet opens;
 *   - opening one closes the others;
 *   - each closed topic says in one line what it is set to, and follows a change;
 *   - a required push check that fails is said on the closed Morning push line;
 *   - every control that was in the sheet is still there, once.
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
const tick = () => new Promise(r => setTimeout(r, 20));

(async () => {
  const w = new JSDOM(fs.readFileSync(HTML, "utf8"), {
    runScripts: "dangerously", url: "https://localhost/", pretendToBeVisual: true,
  }).window;
  await w.eval("appReady");
  const d = w.document, $ = id => d.getElementById(id), ev = s => w.eval(s);
  const secs = () => [...d.querySelectorAll("#setWrap .setSec")];

  console.log("\n--- 1. one section per topic, all closed ---------------------------");
  check("five topics", secs().map(s => s.querySelector("h3").textContent).join("|") ===
    "Profile|Morning push|App version|Laundry|Advanced — advisor server", secs().map(s => s.id));
  $("gearBtn").click(); await tick();
  check("all closed as the sheet opens", secs().every(s => !s.open));
  for (const id of ["genderSeg", "officeDaysSeg", "styleOfficeSeg", "styleSeg", "closetDone", "pushEnabled",
    "pushTime", "saveSchedule", "readyList", "verLine", "verCheck", "splitBox", "loadList", "loadAdd",
    "dryHours", "baseUrl", "saveUrl"]) {
    const el = d.querySelectorAll(`#${id}`);
    check(`${id} is in a topic, once`, el.length === 1 && !!el[0].closest(".setSec .secBody"), el.length);
  }

  console.log("\n--- 2. one open at a time ----------------------------------------");
  const [prof, push, , laundry] = secs();
  prof.open = true; prof.dispatchEvent(new w.Event("toggle"));
  laundry.open = true; laundry.dispatchEvent(new w.Event("toggle"));
  check("opening Laundry closes Profile", laundry.open && !prof.open);

  console.log("\n--- 3. each closed line says what it is set to --------------------");
  ev(`document.querySelector('#officeDaysSeg [data-d="5"]').click()`); await tick(); await tick();
  const ps = $("sumProfile").textContent;
  check("Profile names the gender and office days", /Man|Woman|Neutral/.test(ps) && /office/.test(ps), ps);
  const friOn = d.querySelector('#officeDaysSeg [data-d="5"]').classList.contains("on");
  check("…and follows a change", friOn === /Fri/.test($("sumProfile").textContent), $("sumProfile").textContent);
  $("pushEnabled").checked = false; $("pushEnabled").dispatchEvent(new w.Event("change", {bubbles: true})); await tick();
  check("push off says off", $("sumPush").textContent === "off", $("sumPush").textContent);
  $("pushEnabled").checked = true;
  $("schedStatus").style.display = "block"; $("schedStatus").textContent = "⏰ Armed for 04:00 daily — next: Thu 04:00 (in 20 h)";
  await tick();
  check("armed push names its time", $("sumPush").textContent === "every day at 04:00", $("sumPush").textContent);
  const req = ev(`READY_ROWS.findIndex(r=>!r.optional)`);
  $("readyList").innerHTML = `<li><button data-fix="${req}">Fix</button></li>`; await tick();
  check("a failing required check is said on the closed line",
    /needs attention/.test($("sumPush").textContent) && $("sumPush").classList.contains("warn"), $("sumPush").textContent);
  const opt = ev(`READY_ROWS.findIndex(r=>r.optional)`);
  $("readyList").innerHTML = `<li><button data-fix="${opt}">Fix</button></li>`; await tick();
  check("an optional one is not", !/needs attention/.test($("sumPush").textContent), $("sumPush").textContent);
  $("verLine").textContent = "v1.66 (ui 1.66) · up to date · updates install by themselves"; await tick();
  check("App version line is the short form", $("sumVer").textContent === "v1.66 (ui 1.66) · up to date", $("sumVer").textContent);
  $("dryHours").value = "24";
  $("dryHours").dispatchEvent(new w.Event("change", {bubbles: true})); await tick(); await tick();
  const names = ev(`laundry.loads.map(l=>l.name)`);
  const want = `${names.length} load${names.length > 1 ? "s" : ""}: ${names.join(", ")} · dry: 1 day`;
  check("Laundry names its loads and drying time", names.length > 0 && $("sumLaundry").textContent === want,
    {got: $("sumLaundry").textContent, want});
  check("Advanced shows the server", $("sumAdv").textContent.length > 0 && !/^https?:/.test($("sumAdv").textContent),
    $("sumAdv").textContent);

  console.log(`\n${passed} passed, ${failed} failed`);
  process.exit(failed ? 1 : 0);
})().catch(e => { console.error(e); process.exit(1); });
