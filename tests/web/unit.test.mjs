// node --test tests/web/     (no browser needed)
import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import { spawnSync } from "node:child_process";
import os from "node:os";
import path from "node:path";
import * as T from "../../web/js/transcript.js";
import { docx } from "../../web/js/docx.js";
import { Session } from "../../web/js/session.js";
import { input, results } from "./cases.mjs";
const root = new URL("../../", import.meta.url).pathname;
const expected = JSON.parse(fs.readFileSync(root + "tests/shared/expected.json", "utf8"));
const now = JSON.parse(JSON.stringify(results()));
for (const k of Object.keys(expected)) test("shared conversation: " + k, () => assert.deepEqual(now[k], expected[k]));

test("no known name survives the anonymous copy", () => {
  const p = T.toPseudonymous(T.parse(input.md), input.profiles, input.hide);
  for (const w of ["Rambu", "RAMBU", "Ejak", "Ningsih", "Praijing"]) assert.ok(!(p.text + p.title).includes(w), w);
  assert.equal(new Set(Object.values(p.codes)).size, Object.keys(p.codes).length, "one code, one person");
});
test("damaged and foreign files are read without losing text", () => {
  assert.deepEqual(T.parse("").lines, []);
  assert.equal(T.parse("---\nno end\n[00:00:01] hi").lines[0].text, "hi");
  assert.equal(T.parse("\uFEFF[1:02:03] **A:** x\r\n").lines[0].t, 3723);
  const d = T.parse("[00:00:01] **A:** x"); d.lines[0].text = "satu\n[00:00:09] dua\n\n\ntiga";
  assert.equal(T.parse(T.serialize(d)).lines.length, 1, "typed timestamps never become new lines");
});
test("a replacement is taken literally", () => {
  const d = T.parse("[00:00:01] harga lima"); T.replaceAll(d, "lima", "$& $1"); assert.equal(d.lines[0].text, "harga $& $1");
  const e = T.parse("[00:00:01] (a+b) a+b"); assert.equal(T.replaceAll(e, "a+b", "c"), 2);
});
test("the Word file opens, and holds every word", () => {
  const f = path.join(fs.mkdtempSync(path.join(os.tmpdir(), "rg-")), "x.docx");
  fs.writeFileSync(f, docx({ title: "Uji <&>", info: [["Kosong", ""], ["Ada", "ya"]], paras: T.paragraphs(T.parse(input.md)) }));
  const r = spawnSync("python3", ["-I", "-c", `import zipfile,sys,xml.dom.minidom as m
z=zipfile.ZipFile(sys.argv[1]); assert z.testzip() is None
[m.parseString(z.read(n)) for n in z.namelist()]
sys.stdout.buffer.write(z.read('word/document.xml'))`, f], { encoding: "utf8" });
  assert.equal(r.status, 0, r.stderr);
  assert.match(r.stdout, /Uji &lt;&amp;&gt;/); assert.match(r.stdout, /Ibu Rambu &amp; semua &lt;3\./); assert.doesNotMatch(r.stdout, /Kosong/);
});
test("the offline copy lists every file, and nothing that is gone", () => {
  const sw = fs.readFileSync(root + "web/sw.js", "utf8"), listed = [...sw.matchAll(/"((?:js|css|fonts|icons)\/[^"]+)"/g)].map((m) => m[1]);
  for (const f of listed) assert.ok(fs.existsSync(root + "web/" + f), f + " is listed but missing");
  for (const f of fs.readdirSync(root + "web/js")) assert.ok(listed.includes("js/" + f), "js/" + f + " is not in the offline list");
});
test("versions agree", () => {
  const v = /VERSION = "([\d.]+)"/.exec(fs.readFileSync(root + "web/js/app.js", "utf8"))[1];
  assert.match(fs.readFileSync(root + "web/sw.js", "utf8"), new RegExp("v" + v.replace(".", "\\.")));
});
test("both languages say the same things, and every key used exists", async () => {
  globalThis.localStorage ??= { getItem: () => null, setItem() {} };
  const src = fs.readFileSync(root + "web/js/i18n.js", "utf8"), app = fs.readFileSync(root + "web/js/app.js", "utf8");
  const [en, id] = src.split(/\n\s*id:\s*\{/).map((s) => new Set([...s.matchAll(/(?:^|[\s,{])([a-z][a-z0-9_]*): "/g)].map((m) => m[1])));
  assert.ok(en.size > 100); assert.deepEqual([...en].filter((k) => !id.has(k)), []); assert.deepEqual([...id].filter((k) => !en.has(k)), []);
  const used = [...app.matchAll(/\bt\("([a-z][a-z0-9_]*)"[,)]/g)].map((m) => m[1]);
  assert.deepEqual([...new Set(used)].filter((k) => !en.has(k)), []);
});

// ---- saving
const wait = (ms) => new Promise((r) => setTimeout(r, ms));
function desk(over = {}) {
  const file = { text: "old", n: 0, log: [] };
  const backend = {
    async getMeta() { return { md5Checksum: "m" + file.n }; }, async readText() { return file.text; },
    async updateText(id, text) { file.text = text; file.log.push(text); return { md5Checksum: "m" + ++file.n }; }, ...over.backend };
  const doc = { lines: [{ t: 1, spk: "A", text: "satu" }] };
  const s = new Session({ backend, doc, tx: { id: "x" }, md5: "m0", serialize: () => doc.lines.map((l) => l.text).join("|"), onState() {}, onConflict: over.onConflict || (async () => "mine"), delay: 5, retry: 15 });
  return { s, doc, file };
}
test("saving: the newest words win, one save at a time", async () => {
  const { s, doc, file } = desk(); doc.lines[0].text = "a"; s.touch(); const p = s.save(); doc.lines[0].text = "b"; s.touch(); await p; await s.save();
  assert.equal(file.text, "b"); assert.equal(s.dirty, false);
});
test("saving: a failed save is tried again by itself", async () => {
  let fail = 2; const { s, doc, file } = desk(); const real = s.backend.updateText; s.backend.updateText = async (...a) => { if (fail-- > 0) throw new Error("net"); return real(...a); };
  doc.lines[0].text = "tetap ada"; s.touch(); await wait(120); assert.equal(file.text, "tetap ada"); assert.equal(s.problem, "");
});
test("saving: someone else's version is never written over without asking", async () => {
  let asked = 0; const { s, doc, file } = desk({ onConflict: async () => { asked++; return "theirs"; } }); file.n = 7; file.text = "from the laptop";
  doc.lines[0].text = "mine"; s.touch(); await s.save(); assert.equal(asked, 1); assert.equal(file.text, "from the laptop"); assert.equal(s.dropped, true);
});
test("undo puts back text, voices and joined lines", () => {
  const { s, doc } = desk(); s.remember("spk"); doc.lines[0].spk = "B"; s.remember("typing", 0); doc.lines[0].text = "x"; s.remember("typing", 0); doc.lines[0].text = "xy";
  s.undo(); assert.equal(doc.lines[0].text, "satu"); assert.equal(doc.lines[0].spk, "B"); s.undo(); assert.equal(doc.lines[0].spk, "A"); assert.equal(s.undo(), false); s.drop();
});
