// The real app in a real browser, on a pretend Google Drive. Needs Playwright:  node --test tests/web/browser.test.mjs
import test, { after, before } from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import http from "node:http";
import path from "node:path";
import { createRequire } from "node:module";
import { FakeGoogle } from "./fake-google.mjs";

const web = new URL("../../web/", import.meta.url).pathname, ENGINE = "engine@example.org";
let chromium; for (const from of [import.meta.url, "/"]) try { ({ chromium } = createRequire(from)("playwright")); break; } catch { /* try the next place */ }
const TYPES = { ".html": "text/html", ".js": "text/javascript", ".css": "text/css", ".svg": "image/svg+xml", ".png": "image/png", ".webmanifest": "application/manifest+json", ".woff2": "font/woff2" };
let browser, server, base;
before(async () => {
  server = http.createServer((q, r) => {
    const f = path.join(web, decodeURIComponent(new URL(q.url, "http://x").pathname).replace(/\/$/, "/index.html"));
    if (!f.startsWith(web) || !fs.existsSync(f)) { r.writeHead(404); return r.end(); }
    if (f.endsWith("config.js")) { r.writeHead(200, { "Content-Type": "text/javascript" }); return r.end(`window.RANGNGE_CONFIG={googleClientId:"test",googleApiKey:"",googleAppId:"",engines:[{name:"laptop",email:"${ENGINE}"}]}`); }
    r.writeHead(200, { "Content-Type": TYPES[path.extname(f)] || "application/octet-stream" }); fs.createReadStream(f).pipe(r);
  });
  await new Promise((ok) => server.listen(0, "127.0.0.1", ok));
  base = `http://127.0.0.1:${server.address().port}/`;
  browser = await chromium.launch();
});
after(async () => { await browser?.close(); server?.close(); });

const md = (name, ...lines) => `---\nsource: "${name}"\nstatus: draft\n---\n\n# ${name.replace(/\..*/, "")}\n\n${lines.join("\n")}\n`;
function drive() {
  const g = new FakeGoogle();
  g.add("Penelitian", "", { id: "F", mimeType: "application/vnd.google-apps.folder", parents: [] });
  g.add("rangnge-project.json", JSON.stringify({ app: "Rangnge", version: 1, glossary: [], vocabulary: [], speakers: [{ name: "Ibu Rambu", code: "P01" }, { name: "Ejak", code: "R01" }], settings: {} }));
  for (const [n, who] of [["satu", "Ibu Rambu"], ["dua", "Ejak"]]) {
    g.add(n + ".m4a", "sound of " + n, { mimeType: "audio/mp4" });
    g.add(n + ".transcript.md", md(n + ".m4a", `[00:00:01] **${who}:** Ini rekaman ${n}.`, `[00:00:05] **Speaker 2:** Baris kedua ${n}, kata Rambu.`));
  }
  g.add("baru.m4a", "new sound", { mimeType: "audio/mp4" });
  return g;
}
async function open(g, { phone = false, locale = "en-GB" } = {}) {
  const ctx = await browser.newContext({ locale, serviceWorkers: "block", acceptDownloads: true, viewport: phone ? { width: 390, height: 844 } : { width: 1280, height: 900 } });
  const page = await ctx.newPage();
  page.setDefaultTimeout(8000);
  page.errors = []; page.on("pageerror", (e) => page.errors.push(e.message));
  await page.addInitScript((me) => localStorage.setItem("rangnge.folder." + me, JSON.stringify({ id: "F" })), g.me);
  await g.attach(page);
  await page.goto(base); await page.click(".btn.star"); await page.waitForSelector(".rec");
  return page;
}
const rec = (p, name) => p.locator(".rec", { has: p.locator(".name", { hasText: new RegExp(`^${name}$`) }) });
const go = async (p, name) => { await rec(p, name).click(); await p.waitForSelector(".line"); };
const line = (p, i) => p.locator(".line .text").nth(i);
const type = async (p, i, text) => { await line(p, i).click(); await p.keyboard.press("Control+End"); await p.keyboard.type(text); };
const until = async (fn, what) => { for (let k = 0; k < 160; k++) { if (await fn()) return; await new Promise((r) => setTimeout(r, 50)); } assert.fail("never happened: " + what); };
const done = async (p) => { assert.deepEqual(p.errors, []); await p.context().close(); };
const it = (name, fn) => test(name, { concurrency: false, skip: chromium ? false : "Playwright is not installed" }, fn);

it("typing is saved in Drive", async () => {
  const g = drive(), p = await open(g); await go(p, "satu"); await type(p, 0, " Tambahan");
  await until(() => g.text("satu.transcript.md").includes("Ini rekaman satu. Tambahan"), "saved"); await p.waitForSelector("#savebadge:has-text('Saved')"); await done(p);
});
it("hurrying from one recording to the next never mixes their words", async () => {
  const g = drive(), p = await open(g); g.delay = (u, m) => (m === "PATCH" ? 300 : 120);
  await go(p, "satu"); await type(p, 0, " SATU"); await rec(p, "dua").click(); await rec(p, "satu").click(); await rec(p, "dua").click();
  await p.waitForSelector("h2:has-text('dua')"); await p.waitForSelector(".line:has-text('rekaman dua')"); await type(p, 0, " DUA");
  await until(() => g.text("satu.transcript.md").includes("SATU") && g.text("dua.transcript.md").includes("DUA"), "both saved");
  assert.ok(!g.text("satu.transcript.md").includes("DUA") && !g.text("dua.transcript.md").includes("SATU")); await done(p);
});
it("a sign-in that ran out keeps the words and asks for one tap", async () => {
  const g = drive(); g.expiresIn = 61; const p = await open(g); await go(p, "satu"); const popups = () => p.evaluate(() => window.__popups);
  await p.waitForTimeout(1500); const n = await popups(); await type(p, 0, " aman"); await p.waitForSelector("#notice .banner");
  assert.equal(await popups(), n, "no window opens by itself"); g.expiresIn = 3600; await p.click("#notice .btn");
  await until(() => g.text("satu.transcript.md").includes("aman"), "saved after the tap"); await until(async () => !(await p.locator("#notice .banner").count()), "bar gone"); await done(p);
});
it("no internet: words stay, and are saved when it is back", async () => {
  const g = drive(), p = await open(g); await go(p, "satu"); g.fault.offline = true; await type(p, 0, " luring"); await p.waitForSelector("#notice .banner", { timeout: 20000 });
  g.fault.offline = false; await p.evaluate(() => dispatchEvent(new Event("online"))); await until(() => g.text("satu.transcript.md").includes("luring"), "saved"); await done(p);
});
it("a transcript changed elsewhere: both versions are kept", async () => {
  const g = drive(), p = await open(g); await go(p, "satu"); g.named("satu.transcript.md").body = Buffer.from(md("satu.m4a", "[00:00:01] **Ejak:** Dari laptop."));
  await type(p, 0, " dari web"); await p.waitForSelector(".sheet"); await p.click(".sheet .btn >> nth=-1");
  await until(() => [...g.files.values()].some((f) => f.name.includes("other version")), "copy kept");
  await until(() => { const all = [...g.files.values()].filter((f) => f.name.startsWith("satu") && f.name.endsWith(".md")).map((f) => f.body.toString()).join(); return all.includes("Dari laptop") && all.includes("dari web"); }, "both texts exist"); await done(p);
});
it("a dropped upload carries on where it stopped, and arrives whole", async () => {
  const g = drive(), p = await open(g), body = Buffer.alloc(9 * 1024 * 1024 + 77, 0).map((_, i) => i * 7 % 251); g.fault.dropChunk = 1;
  await p.setInputFiles("input[type=file]", { name: "panjang.mp3", mimeType: "audio/mpeg", buffer: body });
  await until(() => g.named("panjang.mp3"), "uploaded"); assert.ok(g.named("panjang.mp3").body.equals(body)); await rec(p, "panjang").waitFor(); await done(p);
});
it("two recordings with one name do not share a transcript", async () => {
  const g = drive(), p = await open(g); await p.setInputFiles("input[type=file]", { name: "satu.wav", mimeType: "audio/wav", buffer: Buffer.from("other") });
  await until(() => g.named("satu (2).wav"), "renamed"); await done(p);
});
const order = async (p, name) => { await rec(p, name).click(); await p.locator("#detail .btn.star", { hasText: "laptop" }).click(); await p.locator(".sheet .btn.star").click(); };
it("an order: shared first, then flagged; the engine's access ends when the work is back", async () => {
  const g = drive(), p = await open(g); await order(p, "baru");
  await until(() => g.named("baru.rangnge.json")?.properties.rangnge_state === "queued", "flagged");
  await p.locator(".list-pane .btn", { hasText: "Check now" }).waitFor();          // the page has heard that it is sent
  const sc = g.named("baru.rangnge.json"), tx = g.named("baru.transcript.md"), au = g.named("baru.m4a"), has = (f) => f.permissions.some((x) => x.emailAddress === ENGINE);
  assert.ok(has(sc) && has(tx) && has(au)); assert.ok(!has(g.files.get("F")), "never the folder"); assert.ok(!has(g.named("satu.transcript.md")));
  const lastShare = g.log.findLastIndex((x) => x.startsWith("POST") && x.includes("permissions")), flag = g.log.findLastIndex((x) => x === `PATCH /drive/v3/files/${sc.id}`); assert.ok(flag > lastShare);
  const side = JSON.parse(sc.body); side.status.state = "done"; side.result = { meta: { duration: 9 }, segments: [], voices: { "Speaker 1": { seconds: 5, sample: [0, 2], suggestion: ["Ibu Rambu", 0.9, "strong"] } } };
  tx.body = Buffer.from(md("baru.m4a", "[00:00:01] **Speaker 1:** Sudah jadi.")); sc.body = Buffer.from(JSON.stringify(side)); sc.properties = { ...sc.properties, rangnge_state: "done", rangnge_empty: "0" };
  await p.locator(".list-pane .btn", { hasText: "Check now" }).click(); await p.waitForSelector(".line:has-text('Sudah jadi')");
  await until(() => !has(sc) && !has(tx) && !has(au), "access ended");
  await p.locator(".banner .btn").click(); assert.match(await p.locator(".sheet select").first().inputValue(), /^P\d+$/, "a voice stays anonymous even when the machine is sure"); await done(p);
});
it("an order can be cancelled", async () => {
  const g = drive(), p = await open(g); await order(p, "baru"); await p.locator("#detail .btn", { hasText: "Cancel" }).click(); await p.locator(".sheet .btn").last().click();
  await until(() => g.named("baru.rangnge.json").properties.rangnge_state === "cancelled", "cancelled");
  await until(() => !g.named("baru.m4a").permissions.some((x) => x.emailAddress === ENGINE), "unshared"); await p.waitForSelector("#detail .btn.star"); await done(p);
});
it("a failed order says why, in the reader's language", async () => {
  const g = drive(); g.add("baru.transcript.md", "---\nstatus: queued\n---\n");
  g.add("baru.rangnge.json", JSON.stringify({ order: { id: "x" }, status: { state: "failed", message: "No speech was heard in this recording." }, history: [] }), { properties: { rangnge_state: "failed", rangnge_empty: "1" } });
  const p = await open(g, { locale: "id-ID" }); await rec(p, "baru").click(); await p.waitForSelector("#detail:has-text('Tidak terdengar orang berbicara')"); await done(p);
});
it("when sharing is refused, no order is left hanging", async () => {
  const g = drive(), p = await open(g); g.fault.noShare = true; await order(p, "baru"); await p.waitForSelector(".toast:has-text('shar')");
  await p.waitForTimeout(400); assert.notEqual(g.named("baru.rangnge.json")?.properties.rangnge_state, "queued"); await done(p);
});
it("the anonymous copy holds no names, in the text or in the file name", async () => {
  const g = drive(), p = await open(g); await go(p, "satu"); await p.locator(".tools .btn", { hasText: "Export" }).click(); await p.locator(".menu button").last().click();
  const got = []; p.on("download", (d) => got.push(d)); await p.locator(".sheet .btn", { hasText: ".txt" }).click(); await until(() => got.length, "download");
  await p.waitForTimeout(300); const text = fs.readFileSync(await got[0].path(), "utf8"); assert.match(text, /P01: Ini rekaman satu/); assert.doesNotMatch(text, /Rambu/); await done(p);
});
it("split, join, voice and undo from the keyboard", async () => {
  const g = drive(), p = await open(g); await go(p, "satu"); await line(p, 0).click(); await p.keyboard.press("Home"); for (let k = 0; k < 3; k++) await p.keyboard.press("ArrowRight"); await p.keyboard.press("Enter");
  assert.equal(await p.locator(".line").count(), 3); assert.equal(await line(p, 0).textContent(), "Ini"); await p.keyboard.press("Alt+2"); assert.match(await p.locator(".line .spk").nth(1).textContent(), /Ejak/);
  await p.keyboard.press("Control+z"); await p.keyboard.press("Control+z"); assert.equal(await p.locator(".line").count(), 2); assert.equal(await line(p, 0).textContent(), "Ini rekaman satu."); await done(p);
});
it("text that looks like code is only text", async () => {
  const g = drive(); g.named("satu.transcript.md").body = Buffer.from(md("satu.m4a", '[00:00:01] **<img src=x onerror=boom()>:** <script>boom()</script><img src=x onerror="boom()">'));
  const p = await open(g); await go(p, "satu"); assert.equal(await p.locator("#detail img[src=x], #detail script").count(), 0); await done(p);
});
it("busy Google (429, 503) is waited for, not shown as an error", async () => {
  const g = drive(), p = await open(g); g.fault.status = 503; g.fault.count = 2; await go(p, "satu"); await done(p);
});
it("a phone: nothing sticks out sideways", async () => {
  const g = drive(), p = await open(g, { phone: true }); const wide = () => p.evaluate(() => document.documentElement.scrollWidth); assert.ok(await wide() <= 390); await go(p, "satu"); assert.ok(await wide() <= 390); await done(p);
});
