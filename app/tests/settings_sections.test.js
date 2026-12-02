/**
 * settings_sections.test.js — Settings, one topic at a time (user, 2026-12-02: "setting
 * is busy and difficult to navigate. Can we make it topic by topic listing or make it
 * collapsible and expandable per topic?").
 *
 * Pinned:
 *   - every topic is its own collapsible section, closed when the sheet opens;
 *   - opening one closes the others;
 *   - each closed topic says in one line what it is set to, and follows a change;
 *   - a required push check that fails, or a push the phone says is not armed, is said
 *     on the closed Morning push line;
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
  // Saves as slow as the phone's native Preferences: the line must follow the repaint
  // that comes after the save, not guess at it (pre-push gate, 2026-12-02).
  ev(`Plugins.Preferences={set:async({key,value})=>{await new Promise(r=>setTimeout(r,60));localStorage.setItem(key,value)},
       get:async({key})=>({value:localStorage.getItem(key)})}`);
  ev(`document.querySelector('#officeDaysSeg [data-d="5"]').click()`);
  await new Promise(r => setTimeout(r, 2000));
  const ps = $("sumProfile").textContent;
  check("Profile names the gender and office days", /Man|Woman|Neutral/.test(ps) && /office/.test(ps), ps);
  const friOn = d.querySelector('#officeDaysSeg [data-d="5"]').classList.contains("on");
  check("…and follows a change that saves slowly", friOn && /Fri/.test(ps), {friOn, ps});
  $("pushEnabled").checked = false; $("pushEnabled").dispatchEvent(new w.Event("change", {bubbles: true})); await tick();
  check("push off says off", $("sumPush").textContent === "off", $("sumPush").textContent);
  // As launch fills them from the saved schedule, which is what was armed.
  $("pushEnabled").checked = true; $("pushTime").value = "04:00";
  // The phone's own answers, through the real refresh functions.
  const alarm = (st, ready) => ev(`Plugins.OutfitAlarm={status:async()=>(${JSON.stringify(st)}),
      pushReadiness:async()=>(${JSON.stringify(ready)})}`);
  const ALL = {notifications: true, exactAlarm: true, bgLocation: true, batteryUnrestricted: true, fullScreenIntent: true};
  alarm({armed: true, hour: 4, minute: 0}, ALL);
  await ev("refreshSchedStatus()"); await ev("refreshReadiness()"); await tick();
  check("armed push names its time", $("sumPush").textContent === "every day at 04:00" &&
    !$("sumPush").classList.contains("warn"), $("sumPush").textContent);
  for (const k of ["notifications", "exactAlarm", "batteryUnrestricted"]) {
    alarm({armed: true, hour: 4, minute: 0}, {...ALL, [k]: false});
    await ev("refreshReadiness()"); await tick();
    check(`${k} blocked is said on the closed line (Fix button or not)`,
      /needs attention/.test($("sumPush").textContent) && $("sumPush").classList.contains("warn"), $("sumPush").textContent);
  }
  alarm({armed: true, hour: 4, minute: 0}, {...ALL, fullScreenIntent: false});
  await ev("refreshReadiness()"); await tick();
  check("an optional one is not", $("sumPush").textContent === "every day at 04:00", $("sumPush").textContent);
  $("pushEnabled").checked = false; $("pushEnabled").dispatchEvent(new w.Event("change", {bubbles: true})); await tick();
  check("unticked but not saved: the armed alarm still shows, flagged",
    /every day at 04:00 · switched off, not saved/.test($("sumPush").textContent) && $("sumPush").classList.contains("warn"),
    $("sumPush").textContent);
  $("pushEnabled").checked = true; $("pushTime").value = "05:30";
  $("pushTime").dispatchEvent(new w.Event("input", {bubbles: true})); await tick();
  check("a new time not yet saved is flagged", /every day at 04:00 · 05:30 not saved/.test($("sumPush").textContent),
    $("sumPush").textContent);
  $("pushTime").value = "04:00"; $("pushTime").dispatchEvent(new w.Event("input", {bubbles: true})); await tick();
  // Saving it off: the phone disarms, and the line re-reads that rather than keeping "04:00".
  ev(`saveSchedule = async () => { Plugins.OutfitAlarm.status = async () => ({armed:false}); }`);
  $("pushEnabled").checked = false; $("saveSchedule").click(); await tick(); await tick();
  check("saved off reads 'off' once the phone has disarmed", $("sumPush").textContent === "off" &&
    !$("sumPush").classList.contains("warn"), $("sumPush").textContent);
  $("pushEnabled").checked = true;
  alarm({armed: false}, ALL);
  await ev("refreshSchedStatus()"); await tick();
  check("switched on but not armed on the phone is a warning, not 'on'",
    /not armed/.test($("sumPush").textContent) && $("sumPush").classList.contains("warn"), $("sumPush").textContent);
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
