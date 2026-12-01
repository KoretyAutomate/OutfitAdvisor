/**
 * weather_errors.test.js — say what failed (user, 2026-12-01: "it's telling me I
 * can't reach the server" — the DGX had answered 503 "weather unavailable" while
 * Open-Meteo was overloaded; "work on the backup and fix the error message").
 *
 * Pinned:
 *   - a 503 "weather unavailable" is the weather service, not the DGX or Tailscale;
 *   - any other server answer is "the DGX answered with an error";
 *   - only a request with NO answer is "can't reach the DGX — check Tailscale";
 *   - the toast, the outfit card's text and its badge all follow that;
 *   - the request carries the phone's IANA zone, for the server's backup forecast;
 *   - the morning push (Kotlin) tells a weather 503 from no answer, retries it once,
 *     and never calls a server error "couldn't reach".
 *
 * Loads the REAL app/www/index.html in jsdom. Run: npm test
 */
const fs = require("fs");
const path = require("path");
const { JSDOM } = require("jsdom");

const HTML = path.join(__dirname, "..", "www", "index.html");
const WORKER = path.join(__dirname, "..", "android", "app", "src", "main", "java", "com", "korety",
  "outfitadvisor", "AdviceWorker.kt");
let passed = 0, failed = 0;
const check = (name, cond, detail = "") => {
  if (cond) { passed++; console.log(`[PASS] ${name}`); }
  else { failed++; console.log(`[FAIL] ${name}  ${JSON.stringify(detail)}`); }
};
const WX = {lo: 2, hi: 8, desc: "Cloudy", rain: 0, wind: 3, code: 3, emoji: "☁️", swing: 6, feelsLo: 0,
  feelsHi: 6, morning: 3, midday: 6, evening: 5, isRain: false, isSnow: false, date: "2026-12-01"};

(async () => {
  const w = new JSDOM(fs.readFileSync(HTML, "utf8"), {
    runScripts: "dangerously", url: "https://localhost/", pretendToBeVisual: true,
  }).window;
  await w.eval("appReady");
  const ev = s => w.eval(s);
  ev(`state.lat=40.3; state.lon=-74.6; savedToday = async () => null;`);

  // The server's answer, or no answer at all; and whether the phone's own forecast works.
  const answer = (js, localWx) => ev(`
    fetch = async (u, o) => { if (o && o.body) window.__b = JSON.parse(o.body); ${js} };
    fetchWeatherLocal = async () => { ${localWx ? `return ${JSON.stringify(WX)}` : `throw new TypeError("Failed to fetch")`} };`);
  const ask = async () => {
    try { return {res: await ev("getAdvice(40.3,-74.6)")}; }
    catch (e) { return {err: e.message}; }
  };
  const WEATHER_503 = `return {ok:false, status:503, json: async () => ({detail:"weather unavailable"})};`;

  console.log("\n--- 1. the server answered: the weather is down --------------------");
  answer(WEATHER_503, true);
  let {res} = await ask();
  check("a weather 503 is the weather, not the DGX", res && res.why === "weather", res && res.why);
  check("the card says the weather service is down", /weather service is down/i.test(res.text) &&
    !/reach/i.test(res.text), res.text);
  check("the slots say there was no forecast", /no forecast/i.test(res.outfit.base), res.outfit.base);
  check("the toast names the weather service", /weather service is down/i.test(ev(`FAIL_SAYS[${JSON.stringify(res.why)}]`)));
  ev(`renderOutfit(${JSON.stringify(res.outfit)}, "", "offline", ${JSON.stringify(res)})`);
  check("the badge says no forecast, not offline", ev(`$("srcBadge").textContent`) === "no forecast",
    ev(`$("srcBadge").textContent`));

  answer(WEATHER_503, false);
  let {err} = await ask();
  check("no forecast on the phone either: the error is the weather, not the network",
    /weather service is down/i.test(err) && !/connection/i.test(err), err);

  console.log("\n--- 2. the server answered with some other problem -----------------");
  answer(`return {ok:false, status:500, json: async () => ({detail:"Internal Server Error"})};`, true);
  ({res} = await ask());
  check("a 500 is the DGX answering with an error", res.why === "server", res.why);
  check("…said as such, not as unreachable", /answered with an error/i.test(ev(`FAIL_SAYS.server`)) &&
    !/Tailscale/.test(ev(`FAIL_SAYS.server`)));
  answer(`return {ok:false, status:503, json: async () => { throw new SyntaxError("not json"); }};`, true);
  ({res} = await ask());
  check("a 503 that is not about the weather is a server error", res.why === "server", res.why);
  answer(`return {ok:false, status:503, json: async () => ({detail:["weather unavailable"]})};`, true);
  ({res} = await ask());
  check("a non-string detail is not read as the weather", res.why === "server", res.why);

  console.log("\n--- 3. no answer at all -------------------------------------------");
  answer(`throw new TypeError("Failed to fetch");`, true);
  ({res} = await ask());
  check("no answer is unreachable", res.why === "unreachable", res.why);
  check("…and only that says Tailscale", /Tailscale/.test(ev(`FAIL_SAYS.unreachable`)));
  ev(`renderOutfit(${JSON.stringify(res.outfit)}, "", "offline", ${JSON.stringify(res)})`);
  check("the badge still says offline", ev(`$("srcBadge").textContent`) === "offline");

  console.log("\n--- 4. the request carries the zone; run() toasts the reason --------");
  const b = ev("window.__b");
  const zone = ev("Intl.DateTimeFormat().resolvedOptions().timeZone");
  check("the phone's IANA zone goes with the request", b && b.tz === zone && !!zone, {sent: b && b.tz, zone});
  ev(`state.city="Tokyo"; state.cityTz=""`);
  answer(`throw new TypeError("Failed to fetch");`, true);
  await ask();
  check("a typed city with no known zone sends none: the phone's clock is not that city's",
    !("tz" in ev("window.__b")), ev("window.__b"));
  ev(`state.cityTz="Asia/Tokyo"`);
  await ask();
  check("a typed city sends its own zone", ev("window.__b").tz === "Asia/Tokyo", ev("window.__b"));
  ev(`state.city=""; state.cityTz=""`);

  console.log("\n--- 4b. the geocoder's zone, and rain without a probability --------");
  ev(`fetchT = async () => ({json: async () => ({results:[{name:"Apia", latitude:-13.83, longitude:-171.76,
      country_code:"WS", country:"Samoa", timezone:"Pacific/Apia"}]})})`);
  const g = await ev(`geocode("Apia")`);
  check("geocode carries the place's own zone", g.tz === "Pacific/Apia", g);
  const gm = await ev(`geocodeMany("Apia")`);
  check("geocodeMany carries it too", JSON.stringify(gm).includes("Pacific/Apia"), gm);
  const html0 = fs.readFileSync(HTML, "utf8");
  check("a trip's zone goes with its packing request", html0.includes("...(trip.tz?{tz:trip.tz}:{})"));
  check("a found destination keeps its zone",
    (html0.match(/tsheet\.trip\.tz=g\.tz\|\|""/g) || []).length === 2 && html0.includes(`tz:v.tz||""`));
  ev(`renderWeather(${JSON.stringify({...WX, rain: 0, isRain: true, rainKnown: false})})`);
  const chips = ev(`$("wxChips").innerHTML`);
  check("rain with no probability shows 'rain', not 'rain 0%'", /chip rain">rain<\/span>/.test(chips) && !/rain 0%/.test(chips));
  ev(`renderWeather(${JSON.stringify({...WX, rain: 70, isRain: true})})`);
  check("a known probability still shows", /rain 70%/.test(ev(`$("wxChips").innerHTML`)));
  const html = fs.readFileSync(HTML, "utf8");
  check("without a closet the app waits long enough for the server's backup",
    html.includes("ctl.abort(),cl.length?600000:30000)"));
  check("run() toasts the failure's own words", html.includes(`toast(FAIL_SAYS[res.why||"unreachable"])`));
  check("the old blanket toast is gone", !html.includes(`toast("Can't reach the DGX — check Tailscale is connected")`));

  console.log("\n--- 5. the morning push -------------------------------------------");
  const kt = fs.readFileSync(WORKER, "utf8");
  check("a non-200 is no longer the unreachable message",
    !/responseCode != 200\) return Fetch\.Failed/.test(kt) && kt.includes("failureOf(code, said)"));
  check("a weather 503 is retried like no answer", /is Fetch\.Transient, is Fetch\.WeatherDown ->/.test(kt));
  check("…and then says the weather service is down",
    kt.includes("if (r is Fetch.WeatherDown) WEATHER_DOWN_MSG else UNREACHABLE_MSG"));
  check("any other answer says the advisor hit a problem",
    /Fetch\.Failed\(SERVER_ERROR_MSG\)/.test(kt) && kt.includes("postFallback(r.msg)"));
  check("weather 503 means status 503 AND a detail naming the weather",
    /if \(code != 503 \|\| body == null\) return false/.test(kt) && /detail\.contains\("weather", ignoreCase = true\)/.test(kt));
  check("the push sends the phone's zone", kt.includes(`.put("tz", java.util.TimeZone.getDefault().id)`));

  console.log(`\n${passed} passed, ${failed} failed`);
  process.exit(failed ? 1 : 0);
})().catch(e => { console.error(e); process.exit(1); });
