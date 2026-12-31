// Rangnge web app. Vanilla ES modules, no build step, no server: the person's Google Drive is the database.
import { t, getLang, setLang, happened, reason } from "./i18n.js";
import { h, icon, arcs, toast, sheet, confirmSheet, askText, menu, fmtTs, download } from "./ui.js";
import * as TX from "./transcript.js";
import * as OWN from "./byok.js";
import { docx } from "./docx.js";
import { Session, editText } from "./session.js";
import { DriveBackend, FOLDER } from "./drive.js";
import { DemoBackend } from "./demo.js";

export const VERSION = "2.1";
const CFG = Object.assign({ googleClientId: "", googleApiKey: "", googleAppId: "", engines: [] }, window.RANGNGE_CONFIG || {});
const AUDIO = /\.(mp3|wav|m4a|aac|ogg|opus|flac|wma|mp4|m4v|mov|webm|3gp|amr|mkv)$/i;
const PROJECT = "rangnge-project.json", VOICES = "rangnge-voices.json", JSON_T = "application/json", MD = "text/markdown";
const COLOURS = ["#465A0C", "#DB8806", "#785E44", "#475B28", "#49546D", "#B3D56E", "#DFB044", "#8A6D9E", "#5E8C8A", "#A0522D"];
const LANGS = [["id", "Bahasa Indonesia"], ["jw", "Basa Jawa"], ["su", "Basa Sunda"], ["ms", "Bahasa Melayu"], ["en", "English"], ["auto", "Auto"]];
const WAITING = ["queued", "downloaded", "working"];

const S = {
  backend: null, user: null, folder: null, files: [], recs: [], project: null, projectFile: null,
  cur: null, sess: null, open: 0, opening: false, checked: null, checking: false,
  audio: null, audioFor: null, audioUrls: new Map(), demoClock: null, demoTimer: null, detailOpen: false, uploading: 0,
  rows: [], doubt: new Set(), doubtAt: -1,
};
const unsaved = new Set();                       // open transcripts whose last changes are not in Drive yet
const doc = () => S.sess?.doc || null;
const segments = () => S.cur?.side?.result?.segments || [];
const $view = () => document.getElementById("view");
const put = (el, ...kids) => el.replaceChildren(...kids.flat().filter((k) => k != null && k !== false));
const add = (el, ...kids) => el.append(...kids.flat().filter((k) => k != null && k !== false));
const engine = () => CFG.engines[0] || { name: "the laptop engine", email: "" };
const isDemo = () => S.backend?.kind === "demo";
const remember = (k, v) => { try { v == null ? localStorage.removeItem(k) : localStorage.setItem(k, v); } catch {} };
const recall = (k) => { try { return localStorage.getItem(k); } catch { return null; } };
const stamp = () => { const d = new Date(), p = (n) => String(n).padStart(2, "0"); return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())} ${p(d.getHours())}${p(d.getMinutes())}${p(d.getSeconds())}`; };

/** Say what went wrong in plain words; when Google only wants to be asked again, offer exactly that. */
function oops(e, again) {
  console.warn(e);
  if (e.code === "signin") return toast(t("signin_again"), 15000, { label: t("signin_go"), run: () => S.backend.renew().then(() => { flushAll(); again && again(); }).catch(oops) });
  toast(e.code === "offline" ? t("offline") : t("err_generic", { msg: e.message }), 7000);
}

// ------------------------------------------------------------------ theme
function applyTheme(th) {
  document.documentElement.dataset.theme = th;
  document.querySelector('meta[name="theme-color"]').content = th === "night" ? "#1F1B19" : "#F5F3EA";
}
applyTheme(recall("rangnge.theme") || (matchMedia("(prefers-color-scheme: dark)").matches ? "night" : "day"));
function chooseTheme(th) { applyTheme(th); remember("rangnge.theme", th); renderTop(); if (doc()) redrawLines(); }

// ------------------------------------------------------------------ top bar
function renderTop() {
  const night = document.documentElement.dataset.theme === "night";
  put(document.getElementById("top"),
    h("a", { class: "brand", href: "#", onclick: (e) => { e.preventDefault(); S.detailOpen = false; S.folder ? renderProject() : boot(); } },
      h("img", { src: "icons/icon-192.png", alt: "" }), h("b", {}, "Rangnge")),
    h("div", { class: "where grow" }, S.folder ? "· " + S.folder.name : ""),
    isDemo() ? h("span", { class: "chip sun" }, t("demo_badge")) : null,
    S.folder ? h("button", { class: "btn ghost icon", title: t("speakers"), "aria-label": t("speakers"), onclick: openSpeakers }, icon("people")) : null,
    h("button", { class: "btn ghost icon", title: t("theme"), "aria-label": t("theme"), onclick: () => chooseTheme(night ? "day" : "night") }, icon(night ? "sun" : "moon")),
    S.user ? h("button", { class: "btn ghost icon", title: t("settings"), "aria-label": t("settings"), onclick: openSettings }, icon("gear")) : null,
  );
}

// ------------------------------------------------------------------ landing
function boot() {
  S.folder = null;
  renderTop();
  const real = new DriveBackend(CFG);
  const card = h("div", { class: "card raised enter" },
    arcs(84),
    h("h1", { style: { marginTop: "10px" } }, "Rangnge"),
    h("p", { class: "meaning", style: { margin: "6px 0 2px" } }, t("meaning")),
    h("p", { class: "muted", style: { fontSize: "17px", margin: "10px 0 0" } }, t("tagline")),
    h("ul", { class: "promise" },
      h("li", {}, icon("folder"), t("p_drive")), h("li", {}, icon("laptop"), t("p_engine")), h("li", {}, icon("people"), t("p_voices"))),
    real.configured
      ? h("div", { class: "row" },
          h("button", { class: "btn star", onclick: () => signIn(real) }, t("signin")),
          h("button", { class: "btn ghost", onclick: () => signIn(new DemoBackend()) }, t("demo")))
      : h("div", { class: "stack" },
          h("div", { class: "banner" }, h("div", {}, h("b", {}, t("setup_needed")), h("div", { class: "small muted" }, t("setup_hint")))),
          h("button", { class: "btn star", onclick: () => signIn(new DemoBackend()) }, t("demo"))),
    h("div", { class: "row spread", style: { marginTop: "18px" } },
      h("div", { class: "seg", role: "group", "aria-label": t("language") },
        ...["en", "id"].map((l) => h("button", { "aria-pressed": String(getLang() === l), onclick: () => { setLang(l); boot(); } }, l === "en" ? "English" : "Indonesia"))),
      h("a", { class: "small", href: "privacy.html" }, t("privacy"))),
  );
  put($view(), h("div", { class: "landing" }, card));
}

async function signIn(backend) {
  try {
    S.backend = backend;
    S.user = await backend.signIn();
    if (isDemo()) { S.folder = backend.root; return loadProject(); }
    let saved = null;
    try { saved = JSON.parse(recall("rangnge.folder." + (S.user.email || ""))); } catch {}
    if (saved) {
      try { const f = await backend.getMeta(saved.id); if (!f.trashed) { S.folder = f; return loadProject(); } }
      catch (e) { if (e.code || !e.status || e.status >= 500) throw e; /* otherwise: folder gone or no access */ }
    }
    chooseFolder();
  } catch (e) { oops(e); }
}

// ------------------------------------------------------------------ choose folder
function chooseFolder() {
  renderTop();
  const b = S.backend;
  const guard = (fn) => () => fn().catch(oops);
  const pick = guard(async () => {
    const [f] = await b.picker({ folders: true, title: t("pick_folder") });
    if (f) setFolder(await b.getMeta(f.id));
  });
  const make = guard(async () => setFolder(await b.createFolder("Rangnge")));
  put($view(), h("div", { class: "landing" }, h("div", { class: "card raised enter stack" },
    h("span", { class: "eyebrow" }, S.user?.email || ""),
    h("h2", {}, t("choose_title")), h("p", { class: "muted" }, t("choose_sub")),
    h("button", { class: "btn star", onclick: make }, icon("folder"), t("make_folder")),
    h("button", { class: "btn", onclick: pick }, icon("share"), t("pick_folder")),
    h("p", { class: "small faint" }, t("data_body")))));
}

function setFolder(f) {
  leaveRecording();
  S.folder = f; S.recs = []; S.cur = null; S.detailOpen = false;
  for (const u of S.audioUrls.values()) URL.revokeObjectURL(u);
  S.audioUrls.clear();
  remember("rangnge.folder." + (S.user.email || ""), JSON.stringify({ id: f.id, name: f.name }));
  loadProject();
}

// ------------------------------------------------------------------ project
const blankProject = () => ({ app: "Rangnge", version: 1, glossary: [], vocabulary: [], speakers: [], settings: { voice_library: false, auto_assign_voices: false } });

async function loadProject() {
  renderTop();
  put($view(), h("div", { class: "empty" }, arcs(64), t("opening")));
  try {
    const listed = await S.backend.list(S.folder.id);
    S.projectFile = listed.find((f) => f.name === PROJECT) || null;
    S.project = null;
    if (S.projectFile) {
      const raw = await S.backend.readText(S.projectFile.id);          // if this fails we stop: never overwrite settings we could not read
      try { S.project = { ...blankProject(), ...JSON.parse(raw) }; }
      catch { await S.backend.createText(S.folder.id, `rangnge-project (unreadable ${stamp()}).json`, raw, JSON_T); }
    }
    S.project ||= blankProject();
    if (!S.projectFile) S.projectFile = await S.backend.createText(S.folder.id, PROJECT, JSON.stringify(S.project, null, 1), JSON_T);
    await refreshFiles(listed);
    renderProject();
  } catch (e) {
    oops(e, loadProject);
    if (e.status === 404 || e.status === 403) return chooseFolder();
    put($view(), h("div", { class: "card empty stack" }, arcs(64), h("p", {}, t("not_loaded")),
      h("button", { class: "btn star", onclick: () => loadProject() }, t("try_again"))));
  }
}

/** Change the project file: read the newest version first, so the desktop app's or another tab's changes stay. */
async function changeProject(change) {
  try { S.project = { ...blankProject(), ...JSON.parse(await S.backend.readText(S.projectFile.id)) }; }
  catch (e) { if (!(e instanceof SyntaxError)) throw e; }
  change(S.project);
  S.project.updated = new Date().toISOString();
  await S.backend.updateText(S.projectFile.id, JSON.stringify(S.project, null, 1), JSON_T);
}

const profiles = (list = S.project.speakers || []) => list.filter((p) => p.name).map((p, i) => ({ ...p, colour: p.colour || COLOURS[i % COLOURS.length] }));
function colourOf(name) {
  const p = profiles().find((x) => x.name === name);
  if (p) return p.colour;
  const m = /^Speaker (\d+)$/.exec(name || "");
  return m ? COLOURS[(+m[1] - 1) % COLOURS.length] : COLOURS[[...(name || "")].reduce((a, c) => a + c.charCodeAt(0), 0) % COLOURS.length];
}
function addProfile(project, name, extra = {}) {
  project.speakers ||= [];
  if (!name || project.speakers.some((p) => p.name === name)) return;
  project.speakers.push({ name, colour: COLOURS[project.speakers.length % COLOURS.length], ...(/^P\d+$/.test(name) ? { code: name } : {}), ...extra });
}

/** One look at the folder. Everything the list shows comes from this single call. */
async function refreshFiles(listed) {
  const files = listed || await S.backend.list(S.folder.id);
  for (const id of S.project.linked || []) {
    if (files.some((f) => f.id === id)) continue;
    try { const f = await S.backend.getMeta(id); if (!f.trashed) files.push(f); } catch (e) { if (e.code) throw e; }
  }
  S.files = files;
  const byName = new Map();
  for (const f of files) if (!byName.has(f.name)) byName.set(f.name, f);
  const audio = files.filter((f) => AUDIO.test(f.name) && f.mimeType !== FOLDER);
  const old = new Map(S.recs.map((r) => [r.id, r])), claimed = new Set(), changed = [];
  S.recs = audio.sort((a, b) => (a.createdTime || "").localeCompare(b.createdTime || "")).map((f) => {
    const plain = f.name.replace(/\.[^.]+$/, ""), stem = claimed.has(plain) ? f.name : plain;    // a.mp3 and a.wav each get their own transcript
    claimed.add(plain);
    const r = old.get(f.id) || { id: f.id, side: null };
    const tx = byName.get(stem + ".transcript.md") || null, sc = byName.get(stem + ".rangnge.json") || null;
    const was = stateOf(r), sideNew = r.sc && sc && r.sc.md5Checksum !== sc.md5Checksum;
    Object.assign(r, { stem, audio: f, tx, sc });
    if (!sc || sideNew) r.side = null;
    if (old.has(f.id) && was !== stateOf(r)) changed.push(r);
    return r;
  }).sort((a, b) => (b.audio.createdTime || b.audio.modifiedTime || "").localeCompare(a.audio.createdTime || a.audio.modifiedTime || ""));
  S.checked = new Date();
  return changed;
}

async function sideOf(r) {                        // the machine data of one recording, read when it is needed
  if (!r.side && r.sc) { const raw = await S.backend.readText(r.sc.id); try { r.side = JSON.parse(raw); } catch { r.side = null; } }
  return r.side;
}
/** Change the machine data file: newest version first, one change at a time. */
function updateSide(r, change) {
  return (r.sideQueue = (r.sideQueue || Promise.resolve()).catch(() => {}).then(async () => {
    if (!r.sc) return;
    r.side = JSON.parse(await S.backend.readText(r.sc.id));
    if (change(r.side) === false) return;
    const f = await S.backend.updateText(r.sc.id, JSON.stringify(r.side, null, 1), JSON_T);
    r.sc = { ...r.sc, md5Checksum: f.md5Checksum ?? r.sc.md5Checksum };
  }));
}

function stateOf(r) {
  const p = r.sc?.properties || {}, st = p.rangnge_state || r.side?.status?.state;
  if (WAITING.includes(st) || st === "failed") return st;
  if (!r.tx || (p.rangnge_empty === "1" && st !== "done")) return "new";
  return "done";
}
const hasText = (r) => !!r.tx && r.sc?.properties?.rangnge_empty !== "1";

// ------------------------------------------------------------------ asking whether the engine is done
// Nothing runs in the background: Rangnge looks when the page is opened again or when "Check now" is pressed.
async function checkNow(byHand) {
  if (S.checking || !S.folder || !S.recs.some((r) => WAITING.includes(stateOf(r)))) return;
  if (!byHand && S.checked && Date.now() - S.checked < 60000) return;
  if (!byHand && !isDemo() && Date.now() > S.backend.expires) return;          // would need a sign-in window: wait for a tap
  S.checking = true;
  try {
    const changed = await refreshFiles();
    if (S.cur) S.cur = S.recs.find((r) => r.id === S.cur.id) || null;
    if (S.cur && changed.includes(S.cur)) await openRec(S.cur, S.detailOpen); else renderProject();
    for (const r of changed) if (r !== S.cur && stateOf(r) === "done") releaseEngine(r);
    if (byHand && !changed.length) toast(t("still_waiting"));
  } catch (e) { if (byHand) oops(e, () => checkNow(true)); }
  finally { S.checking = false; }
}
document.addEventListener("visibilitychange", () => {
  if (document.visibilityState === "hidden") flushAll(); else checkNow(false);
});

/** The work is back, so the engine account does not need to see these files any more. */
async function releaseEngine(r) {
  if (isDemo()) return;
  try {
    const side = await sideOf(r), email = side?.order?.engine;
    if (!email || side.order.access_ended || email.toLowerCase() === (S.user?.email || "").toLowerCase()) return;
    const shared = [r.audio.id, r.tx?.id];
    if (!S.recs.some((x) => x !== r && WAITING.includes(stateOf(x)))) shared.push(S.projectFile?.id, S.files.find((f) => f.name === VOICES)?.id);
    for (const id of shared.filter(Boolean)) await S.backend.unshare(id, email);
    await updateSide(r, (s) => { s.order.access_ended = new Date().toISOString(); s.history = [...(s.history || []), event("engine access ended")]; });
    await S.backend.unshare(r.sc.id, email);
  } catch (e) { console.warn("could not end the engine's access yet", e); }       // tried again the next time it is opened
}

// ------------------------------------------------------------------ main screen
function renderProject() {
  renderTop();
  const list = h("div", { class: "list-pane card tight" });
  const detail = h("div", { class: "detail-pane", id: "detail" });
  put($view(), h("div", { class: "split" + (S.detailOpen ? " detail-open" : "") }, list, detail));
  renderList(list);
  if (S.cur) renderDetail();
  else put(detail, h("div", { class: "card empty" }, arcs(70), h("p", {}, S.recs.length ? t("select_one") : t("none_yet"))));
}

function renderList(box = document.querySelector(".list-pane")) {
  if (!box) return;
  const input = h("input", { type: "file", accept: "audio/*,video/*,.m4a,.amr,.opus", multiple: true, hidden: true, onchange: (e) => { const f = [...e.target.files]; e.target.value = ""; uploadFiles(f); } });
  const drop = h("div", { class: "drop", tabindex: "0", role: "button", onclick: () => input.click(),
    onkeydown: (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); input.click(); } },
    ondragover: (e) => { e.preventDefault(); drop.classList.add("over"); }, ondragleave: () => drop.classList.remove("over"),
    ondrop: (e) => { e.preventDefault(); drop.classList.remove("over"); uploadFiles([...e.dataTransfer.files]); } },
    icon("upload"), " ", t("drop"));
  const items = S.recs.map((r) => {
    const st = stateOf(r), dot = { done: "done", queued: "wait", downloaded: "wait", working: "wait", failed: "fail" }[st] || "";
    return h("button", { class: "rec", "aria-current": String(S.cur?.id === r.id), onclick: () => openRec(r) },
      h("span", { class: "dot " + dot }), h("span", { class: "grow" }, h("div", { class: "name" }, r.stem), h("div", { class: "sub" }, t("st_" + st))));
  });
  const waiting = S.recs.some((r) => WAITING.includes(stateOf(r)));
  put(box,
    h("div", { class: "spread", style: { padding: "4px 4px 10px" } }, h("span", { class: "eyebrow" }, t("recordings") + ` · ${S.recs.length}`),
      waiting ? h("button", { class: "btn ghost sm", onclick: () => checkNow(true) }, t("check_now"))
        : !isDemo() ? h("button", { class: "btn ghost sm", onclick: () => pickExisting().catch(oops) }, t("add_existing")) : null),
    drop, input, h("div", { style: { marginTop: "8px" } }, ...items));
}

async function uploadFiles(files) {
  const good = files.filter((f) => (AUDIO.test(f.name) || /^(audio|video)\//.test(f.type)) && f.size > 0);
  if (good.length < files.length) toast(t("not_audio", { n: files.length - good.length }), 5000);
  if (!good.length) return;
  S.uploading++;
  try {
    for (const f of good) {
      if (S.files.some((x) => x.name === f.name && +x.size === f.size)) { toast(t("already_here", { name: f.name })); continue; }
      const name = freeName(f.name);
      try {
        const show = (p, waiting) => toast(waiting ? t("upload_waiting", { name, pct: Math.round(p * 100) }) : t("uploading", { name, pct: Math.round(p * 100) }), 600000);
        show(0);
        S.files.push(await S.backend.upload(S.folder.id, f, show, { name }));
        toast(t("uploaded", { name }));
      } catch (e) { oops(e); break; }
    }
    await refreshFiles();
    renderList();
  } catch (e) { oops(e); } finally { S.uploading--; }
}
/** Two recordings with one name would share a transcript, so the newcomer gets " (2)". */
function freeName(name) {
  const m = /^(.*?)(\.[^.]+)?$/.exec(name), ext = m[2] || "", stems = new Set(S.files.map((f) => f.name.replace(/(\.transcript\.md|\.rangnge\.json|\.[^.]+)$/, "").toLowerCase()));
  let s = m[1], k = 2;
  while (stems.has(s.toLowerCase())) s = `${m[1]} (${k++})`;
  return s + ext;
}

async function pickExisting() {
  const got = await S.backend.picker({ mimeTypes: "audio/mpeg,audio/mp3,audio/mp4,audio/aac,audio/amr,audio/3gpp,audio/flac,audio/opus,audio/wav,audio/x-wav,audio/x-m4a,audio/ogg,audio/webm,video/mp4,video/quicktime,video/3gpp", multi: true, title: t("add_existing") });
  if (!got.length) return;
  const elsewhere = [];
  for (const f of got) { const m = await S.backend.getMeta(f.id); if (!(m.parents || []).includes(S.folder.id)) elsewhere.push(m.id); }
  if (elsewhere.length) await changeProject((p) => { p.linked = [...new Set([...(p.linked || []), ...elsewhere])]; });
  await refreshFiles();
  renderProject();
  toast(t("added_existing", { n: got.length }));
}

// ------------------------------------------------------------------ one recording
function leaveRecording() {
  S.sess?.save();                                // goes on by itself; it knows its own file
  S.sess = null;
  stopAudio();
}

async function openRec(r, showDetail = true) {
  const mine = ++S.open;                         // if another recording is opened meanwhile, this one steps back
  leaveRecording();
  S.cur = r; S.detailOpen = showDetail; S.opening = true; S.doubtAt = -1;
  renderProject();
  if (showDetail && innerWidth < 900) scrollTo(0, 0);
  try {
    const st = stateOf(r);
    await sideOf(r);
    let sess = null;
    if (r.tx && !WAITING.includes(st)) {
      sess = [...unsaved].find((x) => x.tx.id === r.tx.id);                 // changes still waiting to be saved: carry on with those
      if (!sess) {
        const meta = await S.backend.getMeta(r.tx.id), d = TX.parse(await S.backend.readText(r.tx.id));
        if (!TX.isPlaceholder(d) && (d.lines.length || d.extra.length)) sess = makeSession(r, d, meta);
      }
    }
    if (mine !== S.open) return;
    S.sess = sess;
    if (st === "done") releaseEngine(r);
  } catch (e) { if (mine === S.open) oops(e, () => openRec(r)); }
  finally { if (mine === S.open) { S.opening = false; renderDetail(); } }
}

function makeSession(r, d, meta) {
  return new Session({
    backend: S.backend, doc: d, tx: r.tx, md5: meta?.md5Checksum, serialize: () => TX.serialize(d),
    onState: (s) => {
      s.dirty || s.saving ? unsaved.add(s) : unsaved.delete(s);
      if (s === S.sess) drawSaveBadge();
      renderNotice();
    },
    onFirstSave: () => updateSide(r, (x) => { if (!x.order && !x.history) return false; x.history = [...(x.history || []), event("edited in the web app")]; }).catch(() => {}),
    onConflict: (theirs) => settle(r, d, theirs),
  });
}

/** The transcript changed in Drive since it was opened here (another device, the desktop app). Both versions are kept. */
async function settle(r, mineDoc, theirs) {
  if (TX.serialize(TX.parse(theirs)) === TX.serialize(mineDoc)) return "mine";
  const other = `${r.stem}.other version ${stamp()}.md`;
  const mine = await confirmSheet(t("conflict_title"), t("conflict_body", { name: r.stem, file: other }), t("conflict_mine"), t("conflict_theirs"));
  await S.backend.createText(S.folder.id, other, mine ? theirs : TX.serialize(mineDoc), MD);
  if (mine) return "mine";
  setTimeout(() => S.cur === r && openRec(r), 0);
  return "theirs";
}
function flushAll() { for (const s of unsaved) s.save(); S.sess?.save(); }
addEventListener("online", flushAll);
addEventListener("beforeunload", (e) => { if (unsaved.size || S.uploading) { flushAll(); e.preventDefault(); e.returnValue = ""; } });

// a quiet bar under the top bar while something could not be saved
function renderNotice() {
  const box = document.getElementById("notice"), stuck = [...unsaved].filter((s) => s.problem);
  if (!stuck.length) return put(box);
  const signin = stuck.some((s) => s.problem === "signin");
  put(box, h("div", { class: "banner", role: "alert" },
    h("div", { class: "grow" }, h("b", {}, t(signin ? "signin_again" : "not_saved")), h("div", { class: "small muted" }, t(signin ? "signin_why" : "not_saved_sub"))),
    h("button", { class: "btn star sm", onclick: () => (signin ? S.backend.renew() : Promise.resolve()).then(flushAll).catch(oops) }, t(signin ? "signin_go" : "try_again"))));
}

function renderDetail() {
  const box = document.getElementById("detail");
  if (!box || !S.cur) return;
  const r = S.cur, st = stateOf(r), eng = engine(), d = doc();
  S.rows = [];
  const parts = [h("div", { class: "card raised" },
    h("div", { class: "spread" },
      h("button", { class: "btn ghost sm only-phone", onclick: () => { S.detailOpen = false; renderProject(); } }, icon("left"), t("back")),
      h("span", { class: "eyebrow grow clip" }, r.audio.name), d ? h("span", { id: "savebadge" }) : null),
    h("h2", { style: { margin: "6px 0 0" } }, r.stem))];
  parts.push(h("div", { class: "card tight player-card" + (d ? " stick" : "") }, playerEl()));

  if (WAITING.includes(st)) {
    const at = st === "queued" ? 0 : 1;
    parts.push(h("div", { class: "card empty" }, arcs(70),
      h("h3", {}, t(st === "queued" ? "waiting_title" : "on_engine_title", { name: eng.name })),
      h("p", { class: "muted" }, t(st === "queued" ? "waiting_sub" : "on_engine_sub", { name: eng.name })),
      h("div", { class: "steps" }, ...[t("step_sent"), t("step_engine", { name: eng.name }), t("step_back")].map((lbl, i) =>
        h("span", { class: "step" + (i <= at ? " on" : "") + (i === at + 1 ? " next" : "") }, lbl))),
      h("div", { class: "row", style: { justifyContent: "center", marginTop: "14px" } },
        h("button", { class: "btn sm", onclick: () => checkNow(true) }, t("check_now")),
        h("button", { class: "btn ghost sm", onclick: openDetails }, t("details")),
        h("button", { class: "btn ghost sm", onclick: () => cancelOrder(r) }, t("cancel_order")))));
  } else if (S.opening) {
    parts.push(h("div", { class: "card empty" }, arcs(56), t("opening_one")));
  } else {
    if (st === "failed") parts.push(h("div", { class: "card stack" }, h("h3", {}, t("failed_title")), h("p", { class: "muted small" }, reason(r.side?.status?.message) || t("failed_sub")), d ? null : actionButtons()));
    if (!d && st !== "failed") parts.push(h("div", { class: "card empty stack" }, arcs(70), h("h3", {}, t("no_transcript")), h("p", { class: "muted" }, t("no_transcript_sub")), actionButtons()));
    if (d) parts.push(voicesBanner(), toolbar(), transcriptEl());
  }
  put(box, ...parts);
  drawSaveBadge();
  S.drawPlayer?.();
}

function voicesBanner() {
  const voices = S.cur.side?.result?.voices || {};
  const pending = Object.values(voices).filter((v) => !v.confirmed), auto = Object.values(voices).filter((v) => v.auto).map((v) => v.confirmed);
  if (pending.length) return h("div", { class: "banner" }, h("div", { class: "grow" }, h("b", {}, t("voices_pending", { n: pending.length })), h("div", { class: "small muted" }, t("voices_pending_sub"))),
    h("button", { class: "btn star sm", onclick: openVoices }, t("who")));
  if (auto.length) return h("div", { class: "banner green" }, h("div", { class: "grow small" }, t("voices_auto", { names: auto.join(", ") })), h("button", { class: "btn sm", onclick: openVoices }, t("who")));
  return null;
}

function toolbar() {
  const eng = engine(), voices = Object.keys(S.cur.side?.result?.voices || {}).length;
  return h("div", { class: "row tools" },
    h("button", { class: "btn sm", id: "nextdoubt", onclick: nextDoubt }),
    h("button", { class: "btn sm", onclick: exportMenu }, icon("download"), t("export")),
    h("button", { class: "btn sm wide", onclick: openGlossary }, icon("book"), t("glossary")),
    h("span", { class: "grow" }),
    h("button", { class: "btn ghost sm icon", "aria-label": t("more"), title: t("more"), onclick: (e) => menu(e, [
      { label: t("undo"), key: "Ctrl Z", run: undo },
      { label: t("replace"), run: openReplace }, { label: t("glossary"), run: openGlossary },
      voices ? { label: t("who"), run: openVoices } : { label: t("find_speakers", { name: eng.name }), run: () => sendToEngine("speakers") },
      { label: t("details"), run: openDetails }, { label: t("shortcuts"), run: openShortcuts }, "-",
      { label: t("resend", { name: eng.name }), run: () => sendToEngine("full") }, { label: t("send_own"), run: transcribeOwn }]) }, icon("more")));
}

function actionButtons() {
  return h("div", { class: "row", style: { justifyContent: "center" } },
    h("button", { class: "btn star", onclick: () => sendToEngine("full") }, icon("laptop"), t("send_engine", { name: engine().name })),
    h("button", { class: "btn", onclick: transcribeOwn }, icon("key"), t("send_own")));
}

function drawSaveBadge() {
  const el = document.getElementById("savebadge"), s = S.sess;
  if (!el || !s) return;
  el.className = "chip" + (s.dirty || s.saving ? " sun" : "");
  put(el, s.dirty || s.saving ? null : icon("check"), isDemo() ? t("demo_saved") : t(s.problem ? "unsaved" : s.saving ? "saving" : s.dirty ? "unsaved" : "saved"));
}

// ------------------------------------------------------------------ player
const now = () => (S.audio ? S.audio.currentTime : S.demoClock?.t || 0);
const playing = () => (S.audio ? !S.audio.paused : !!S.demoClock?.on);
const duration = () => (S.audio && isFinite(S.audio.duration) ? S.audio.duration : (S.cur?.side?.result?.meta?.duration || S.cur?.audio.duration || 0));

function playerEl() {
  const playBtn = h("button", { class: "btn green icon play", onclick: () => togglePlay() });
  const time = h("span", { class: "small muted mono time" });
  const fill = h("div", { class: "fill" }), knob = h("div", { class: "knob" });
  const scrub = h("div", { class: "scrub", role: "slider", "aria-label": t("position"), "aria-valuemin": 0, tabindex: "0" }, h("div", { class: "track" }), fill, knob);
  const speed = h("select", { class: "speed", "aria-label": t("speed"), title: t("speed"), onchange: (e) => { S.speed = +e.target.value; if (S.audio) S.audio.playbackRate = S.speed; } },
    ...[0.5, 0.75, 1, 1.25, 1.5, 2].map((v) => h("option", { value: v, selected: v === (S.speed || 1) }, v + "×")));
  const follow = h("input", { type: "checkbox", checked: S.follow !== false, onchange: (e) => { S.follow = e.target.checked; } });
  let marked = null, wasPlaying = null;
  S.drawPlayer = () => {
    const d = duration(), p = d ? Math.min(1, now() / d) : 0;
    fill.style.width = p * 100 + "%"; knob.style.left = p * 100 + "%";
    time.textContent = `${fmtTs(now())} / ${d ? fmtTs(d) : "--:--:--"}`;
    scrub.setAttribute("aria-valuemax", Math.round(d)); scrub.setAttribute("aria-valuenow", Math.round(now())); scrub.setAttribute("aria-valuetext", fmtTs(now()));
    if (playing() !== wasPlaying) { wasPlaying = playing(); put(playBtn, icon(wasPlaying ? "pause" : "play")); playBtn.setAttribute("aria-label", t(wasPlaying ? "pause" : "play")); }
    const key = d + "|" + [...S.doubt].join();
    if (d && doc() && key !== marked) {                  // little marks where the machine was unsure
      marked = key; scrub.querySelectorAll(".mark").forEach((m) => m.remove());
      for (const i of S.doubt) if (doc().lines[i]) scrub.append(h("i", { class: "mark", style: { left: (doc().lines[i].t / d) * 100 + "%" }, title: t("doubt_tip") }));
    }
    highlight(now(), S.follow !== false && playing());
  };
  const at = (e) => { const b = scrub.getBoundingClientRect(); return Math.max(0, Math.min(1, (e.clientX - b.left) / b.width)) * duration(); };
  scrub.onpointerdown = (e) => { scrub.setPointerCapture(e.pointerId); seek(at(e)); scrub.onpointermove = (m) => seek(at(m)); };
  scrub.onpointerup = scrub.onpointercancel = () => { scrub.onpointermove = null; };
  scrub.onkeydown = (e) => { const s = { ArrowLeft: -5, ArrowRight: 5, PageDown: -30, PageUp: 30 }[e.key]; if (s && !e.altKey) { e.preventDefault(); seek(now() + s); } };
  return h("div", { class: "player" }, scrub,
    h("div", { class: "controls" },
      h("button", { class: "btn ghost icon", "aria-label": t("back5"), title: t("back5"), onclick: () => seek(now() - 5) }, icon("back")),
      playBtn,
      h("button", { class: "btn ghost icon", "aria-label": t("fwd5"), title: t("fwd5"), onclick: () => seek(now() + 5) }, icon("fwd")),
      time, h("span", { class: "grow" }), speed,
      h("label", { class: "small muted row follow" }, follow, t("follow"))));
}

/** Bring the sound of the open recording here (once). Returns false in the demo, which has a pretend clock. */
async function ensureAudio() {
  const r = S.cur;
  if (!r) return false;
  if (isDemo()) { S.demoClock ||= { t: 0, on: false, timer: null }; return false; }
  if (S.audio && S.audioFor === r.id) return true;
  if (!S.audioUrls.has(r.id)) {
    r.fetching ||= S.backend.readBlob(r.audio.id, (p) => S.cur === r && toast(t("fetching", { pct: Math.round(p * 100) }), 600000))
      .then((b) => { S.audioUrls.set(r.id, URL.createObjectURL(b)); document.querySelector(".toast")?.remove(); })
      .finally(() => { r.fetching = null; });
    await r.fetching;
  }
  if (S.cur !== r) return null;                  // moved on to another recording while it was coming
  if (S.audio && S.audioFor === r.id) return true;
  const a = new Audio(S.audioUrls.get(r.id));
  a.preload = "auto"; a.playbackRate = a.defaultPlaybackRate = S.speed || 1;
  a.ontimeupdate = a.onplay = a.onpause = a.onloadedmetadata = () => S.audio === a && S.drawPlayer?.();
  a.onerror = () => S.audio === a && toast(t("cannot_play"), 8000);
  S.audio = a; S.audioFor = r.id;
  if (a.readyState < 1) await new Promise((ok) => { a.addEventListener("loadedmetadata", ok, { once: true }); a.addEventListener("error", ok, { once: true }); setTimeout(ok, 8000); });
  return S.audio === a ? true : null;
}

async function togglePlay() {
  try {
    const real = await ensureAudio();
    if (real === null) return;
    if (!playing() && now() > 0) await seek(now() - 1.5);           // like a transcriber's pedal: start again a breath earlier
    if (real) { S.audio.paused ? await S.audio.play() : S.audio.pause(); return; }
    demoPlay(!S.demoClock.on);
  } catch (e) { if (e.name !== "AbortError") oops(e, togglePlay); }
}
function demoPlay(on) {
  const c = S.demoClock;
  c.on = on; clearInterval(c.timer);
  if (on) c.timer = setInterval(() => { c.t += 0.25 * (S.speed || 1); if (c.t >= (duration() || 60)) demoPlay(false); S.drawPlayer?.(); }, 250);
  S.drawPlayer?.();
}
async function seek(sec, play = false) {
  try {
    const real = await ensureAudio();
    if (real === null) return;
    sec = Math.max(0, duration() ? Math.min(sec, duration()) : sec);
    if (real) { S.audio.currentTime = sec; if (play) await S.audio.play(); }
    else { S.demoClock.t = sec; if (play && !S.demoClock.on) demoPlay(true); }
    S.drawPlayer?.();
  } catch (e) { if (e.name !== "AbortError") oops(e, () => seek(sec, play)); }
}
function stopAudio() {
  if (S.audio) { S.audio.pause(); S.audio.removeAttribute("src"); S.audio = null; S.audioFor = null; }
  if (S.demoClock) { clearInterval(S.demoClock.timer); S.demoClock = null; }
}

let lit = null;
function highlight(sec, scroll) {
  const d = doc();
  if (!d || !S.rows.length) return;
  let lo = 0, hi = d.lines.length;                   // last line that has started
  while (lo < hi) { const m = (lo + hi) >> 1; if (d.lines[m].t <= sec + 0.2) lo = m + 1; else hi = m; }
  const row = sec > 0 ? S.rows[lo - 1] : null;
  if (row === lit && (!row || row.classList.contains("now"))) return;
  lit?.classList.remove("now"); row?.classList.add("now"); lit = row;
  if (scroll && row && !document.activeElement?.classList?.contains("text")) row.scrollIntoView({ block: "center", behavior: "smooth" });
}

// ------------------------------------------------------------------ transcript editor
function transcriptEl() {
  const front = doc().front.filter((f) => /^(transcribed|engine|model|language|duration):/.test(f)).map((f) => f.slice(f.indexOf(":") + 1).trim()).filter(Boolean).join(" · ");
  const box = h("div", { class: "transcript", id: "lines" });
  fillLines(box);
  return h("div", { class: "card" }, front ? h("div", { class: "front", style: { marginBottom: "8px" } }, front) : null, box,
    h("p", { class: "tiny faint", style: { marginBottom: 0 } }, t("edit_hint")));
}
function fillLines(box) {
  const d = doc(), was = S.sess.reviewed;
  S.doubt = new Set([...TX.doubtLines(d.lines, segments())].filter((i) => !was.has(d.lines[i])));
  S.rows = d.lines.map((l, i) => lineEl(l, i));
  put(box, ...S.rows);
  lit = null;
  setTimeout(drawDoubtButton, 0);
}
function redrawLines(focus) {                      // after a change to the lines themselves; the player stays as it is
  const box = document.getElementById("lines");
  if (!box || !doc()) return;
  const y = scrollY;
  fillLines(box);
  scrollTo(0, y);
  S.drawPlayer?.();
  if (focus) caret(focus.i, focus.at);
}
function caret(i, at = 0) {
  const el = S.rows[i]?.querySelector(".text");
  if (!el) return;
  el.focus();
  const node = el.firstChild;
  if (node) { const s = getSelection(); s.collapse(node, Math.min(at, node.length)); }
}
function caretAt(el) {                             // how many letters stand before the caret
  const s = getSelection();
  if (!s.rangeCount || !el.contains(s.anchorNode)) return null;
  const r = s.getRangeAt(0).cloneRange(); r.selectNodeContents(el); r.setEnd(s.getRangeAt(0).startContainer, s.getRangeAt(0).startOffset);
  return { at: r.toString().length, empty: s.isCollapsed };
}

function lineEl(l, i) {
  const night = document.documentElement.dataset.theme === "night", doubt = S.doubt.has(i);
  const text = h("div", { class: "text", contenteditable: "true", role: "textbox", "aria-multiline": "true", "aria-label": `${fmtTs(l.t)} ${l.spk || ""}`, spellcheck: "false", title: doubt ? t("doubt_tip") : null });
  text.textContent = l.text;
  editText(text, (value) => {
    if (l.text === value) return;
    S.sess.remember("typing", l);
    l.text = value;
    if (S.doubt.has(i)) { S.sess.reviewed.add(l); S.doubt.delete(i); row.classList.remove("doubt"); text.removeAttribute("title"); drawDoubtButton(); }   // you have been here
    S.sess.touch();
  });
  text.onkeydown = (e) => {
    if (e.isComposing) return;
    if (e.key === "Enter" && !e.shiftKey && !e.ctrlKey && !e.metaKey && !e.altKey) { e.preventDefault(); const c = caretAt(text); if (c) splitAt(i, c.at); }
    if (e.key === "Backspace" && i > 0) { const c = caretAt(text); if (c && c.empty && c.at === 0) { e.preventDefault(); joinUp(i); } }
  };
  const colour = l.spk && colourOf(l.spk);
  const spk = h("button", { class: "spk" + (l.spk ? "" : " none"), "aria-label": `${t("speaker")}: ${l.spk || t("remove_speaker")}`, style: colour ? `--c:${colour};background:${colour}${night ? "55" : "22"}` : null, onclick: (e) => speakerMenu(e, i) }, l.spk || "＋");
  const row = h("div", { class: "line" + (doubt ? " doubt" : "") },
    h("button", { class: "ts", onclick: () => seek(l.t, true), title: t("play") }, fmtTs(l.t)),
    h("div", { class: "body" }, spk, text),
    h("button", { class: "more", "aria-label": t("line_more"), onclick: (e) => lineMenu(e, i, text) }, icon("more")));
  row.oncontextmenu = (e) => { if (!getSelection().isCollapsed) return; e.preventDefault(); lineMenu(e, i, text); };   // with text selected, the browser's own menu
  return row;
}

function change(kind, fn, focus) {                  // every change to the lines goes through here, so it can be undone
  S.sess.remember(kind);
  const r = fn(doc());
  S.sess.touch();
  redrawLines(typeof focus === "function" ? focus(r) : focus);
  return r;
}
function undo() {
  if (!S.sess?.undo()) return toast(t("nothing_to_undo"));
  redrawLines();
  toast(t("undone"), 1500);
}
function splitAt(i, at) {
  const l = doc().lines[i];
  if (!l.text.slice(0, at).trim() || !l.text.slice(at).trim()) return;
  change("split", (d) => TX.splitLine(d, i, at, segments(), playing() ? now() : null), { i: i + 1, at: 0 });
}
function joinUp(i) { change("join", (d) => TX.mergeUp(d, i), (at) => ({ i: i - 1, at })); }

function lineMenu(e, i, text) {
  const l = doc().lines[i], c = text && caretAt(text), sel = String(getSelection()).trim(), word = sel && sel.length < 60 && text.contains(getSelection().anchorNode) ? sel : "";
  menu(e, [
    { label: t("copy_quote"), run: () => copy(TX.quote(doc(), l, S.cur.audio.name)) },
    word ? { label: t("always_correct", { word }), run: () => openGlossary([word, ""]) } : null,
    c && c.at > 0 && c.at < l.text.length ? { label: t("split_here"), key: "Enter", run: () => splitAt(i, c.at) } : null,
    i > 0 ? { label: t("join_up"), key: "⌫", run: () => joinUp(i) } : null,
    { label: t("line_below"), run: () => change("line", (d) => d.lines.splice(i + 1, 0, { t: l.t, spk: null, text: "" }), { i: i + 1, at: 0 }) },
    "-",
    { label: t("remove_line"), run: () => { change("remove", (d) => d.lines.splice(i, 1)); toast(t("line_removed"), 6000, { label: t("undo"), run: undo }); } },
  ]);
}
const copy = (s) => navigator.clipboard.writeText(s).then(() => toast(t("copied")), () => toast(t("err_generic", { msg: "clipboard" })));

function knownNames() { return [...new Set([...profiles().map((p) => p.name), ...doc().lines.map((l) => l.spk).filter(Boolean)])]; }
function speakerMenu(e, i) {
  const l = doc().lines[i];
  menu(e, [
    ...knownNames().map((n, k) => ({ label: n, swatch: colourOf(n), key: k < 9 ? "Alt " + (k + 1) : null, run: () => setSpeaker(i, n) })),
    "-",
    { label: t("new_speaker"), run: async () => {
      const n = TX.cleanName(await askText(t("new_speaker_q"), t("save"), t("cancel")));
      if (!n) return;
      try { await changeProject((p) => addProfile(p, n)); } catch (err) { oops(err); }
      setSpeaker(doc().lines.indexOf(l), n);
    } },
    { label: t("remove_speaker"), key: "Alt 0", run: () => setSpeaker(i, null) },
  ]);
}
function setSpeaker(i, name, focus) { if (i >= 0 && doc().lines[i]) change("speaker", (d) => { d.lines[i].spk = name; }, focus); }

// ------------------------------------------------------------------ passages the machine was unsure about
function drawDoubtButton() {
  const b = document.getElementById("nextdoubt");
  if (!b) return;
  b.hidden = !S.doubt.size;
  put(b, icon("wave"), t("next_doubt", { n: S.doubt.size }));
}
function nextDoubt() {
  const all = [...S.doubt].sort((a, b) => a - b);
  if (!all.length) return toast(t("no_doubt"));
  const i = all.find((x) => x > S.doubtAt) ?? all[0];
  S.doubtAt = i;
  S.rows[i].scrollIntoView({ block: "center", behavior: "smooth" });
  seek(doc().lines[i].t, true);
}

// ------------------------------------------------------------------ keyboard
addEventListener("keydown", (e) => {
  if (!doc() || document.querySelector(".scrim, .menu")) return;
  const el = document.activeElement, typing = el?.matches?.("input, select, textarea, [contenteditable]"), inLine = el?.classList?.contains("text");
  const i = inLine ? S.rows.indexOf(el.closest(".line")) : -1, mod = e.ctrlKey || e.metaKey;
  const go = (fn) => { e.preventDefault(); fn(); };
  if (e.code === "Space" && (e.ctrlKey || !(typing || el?.matches?.("button, a, [role=slider], [role=button]")))) return go(togglePlay);
  if (e.key === "F8") return go(togglePlay);
  if (e.altKey && !mod && e.key === "ArrowLeft") return go(() => seek(now() - 5));
  if (e.altKey && !mod && e.key === "ArrowRight") return go(() => seek(now() + 5));
  if (e.altKey && !mod && e.key === "ArrowDown") return go(nextDoubt);
  if (e.altKey && !mod && /^Digit\d$/.test(e.code) && i >= 0) {
    const k = +e.code[5], c = caretAt(el), n = k ? knownNames()[k - 1] : null;
    if (!k || n) return go(() => setSpeaker(i, n, { i, at: c?.at || 0 }));
  }
  if (mod && !e.shiftKey && !e.altKey && e.key.toLowerCase() === "z" && (inLine || !typing)) return go(undo);
  if (mod && e.key.toLowerCase() === "s") return go(() => S.sess.save({ quiet: false }));
});
function openShortcuts() {
  const rows = [["Ctrl Space · F8", "k_play"], ["Alt ← →", "k_skip"], ["Alt ↓", "k_doubt"], ["Alt 1–9 · Alt 0", "k_speaker"], ["Enter", "k_split"], ["⌫", "k_join"], ["Ctrl Z", "k_undo"], ["Ctrl S", "k_save"]];
  sheet((box, close) => add(box, h("h2", {}, t("shortcuts")), h("dl", { class: "kv keys" }, ...rows.flatMap(([k, v]) => [h("dt", {}, h("kbd", {}, k)), h("dd", {}, t(v))])),
    h("div", { class: "row end" }, h("button", { class: "btn", onclick: close }, t("close")))));
}

function openReplace() {
  sheet((box, close) => {
    const find = h("input", { type: "text", autofocus: true, "aria-label": t("find"), placeholder: t("find") }), rep = h("input", { type: "text", "aria-label": t("replace_with"), placeholder: t("replace_with") });
    const word = h("input", { type: "checkbox", checked: true }), cs = h("input", { type: "checkbox" }), n = h("p", { class: "small muted", role: "status" }, " ");
    const opt = (dry) => ({ word: word.checked, matchCase: cs.checked, dry });
    const count = () => { n.textContent = find.value ? t("found_n", { n: TX.replaceAll(doc(), find.value, "", opt(true)) }) : " "; };
    for (const x of [find, word, cs]) x.oninput = count;
    add(box, h("form", { class: "stack", onsubmit: (e) => {
      e.preventDefault();
      if (!find.value) return;
      const k = change("replace", (d) => TX.replaceAll(d, find.value, rep.value, opt(false)));
      close(); toast(t("replaced_n", { n: k }), 6000, { label: t("undo"), run: undo });
    } }, h("h2", {}, t("replace")), find, rep,
      h("div", { class: "row" }, h("label", { class: "row small check" }, word, t("whole_word")), h("label", { class: "row small check" }, cs, t("match_case"))), n,
      h("div", { class: "row end" }, h("button", { type: "button", class: "btn ghost", onclick: close }, t("cancel")), h("button", { class: "btn green" }, t("replace_all")))));
  });
}

// ------------------------------------------------------------------ engine request (the laptop)
const uuid = () => (crypto.randomUUID ? crypto.randomUUID() : Date.now().toString(36) + Math.random().toString(36).slice(2));
const event = (what, extra = {}) => ({ at: new Date().toISOString(), what, by: S.user?.email || "", ...extra });

/** Before a machine writes over a transcript, the version people worked on is copied to its own file. */
async function keepCopy(r) {
  if (!hasText(r)) return null;
  if (S.sess?.tx.id === r.tx.id && !(await S.sess.save({ quiet: false }))) throw new Error(t("save_first"));
  const text = await S.backend.readText(r.tx.id);
  if (TX.isPlaceholder(TX.parse(text))) return null;
  const name = `${r.stem}.before ${stamp()}.md`;
  await S.backend.createText(S.folder.id, name, text, MD);
  return name;
}

async function sendToEngine(mode = "full") {
  const eng = engine(), r = S.cur;
  if (!eng.email && !isDemo()) return toast(t("no_engine"));
  const again = stateOf(r) !== "new" || hasText(r), order = r.side?.order || {};
  // 1. what the engine should know (the person fills this in)
  const opts = await new Promise((resolve) => {
    let answer = null;
    sheet((box, close) => {
      const lang = h("select", {}, ...LANGS.map(([k, v]) => h("option", { value: k, selected: k === (order.language || S.project.settings?.language || "id") }, v)));
      const ppl = h("select", {}, h("option", { value: "auto" }, t("auto")), ...[1, 2, 3, 4, 5, 6, 7, 8].map((n) => h("option", { value: n, selected: String(order.speakers) === String(n) }, n)),
        mode === "speakers" ? null : h("option", { value: "none" }, t("no_voices")));
      const desc = h("textarea", { rows: 3, placeholder: t("desc_ph") });
      desc.value = order.description || "";
      const date = h("input", { type: "date", value: order.recorded || (r.audio.createdTime || r.audio.modifiedTime || "").slice(0, 10) });
      const verb = mode === "speakers" ? t("find_speakers", { name: eng.name }) : t(again ? "resend" : "send_engine", { name: eng.name });
      const field = (label, el) => h("label", { class: "field" }, h("span", {}, label), el);
      add(box, h("h2", {}, verb), h("p", { class: "small muted" }, t("order_explain", { name: eng.name })),
        h("div", { class: "stack", style: { marginTop: "12px" } },
          mode === "speakers" ? null : field(t("lang"), lang), field(t("people"), ppl), field(t("recorded_on"), date), field(t("desc"), desc)),
        again ? h("p", { class: "small faint" }, t(mode === "speakers" ? "speakers_note" : "resend_note")) : null,
        h("div", { class: "row end" },
          h("button", { class: "btn ghost", onclick: close }, t("cancel")),
          h("button", { class: "btn star", onclick: () => { answer = { language: lang.value, speakers: ppl.value, description: desc.value.trim(), recorded: date.value }; close(); } }, verb)));
    }, () => resolve(answer));
  });
  if (!opts) return;
  toast(t("sending"), 60000);
  try {
    const kept = await keepCopy(r);
    // 2. the files the engine will need: only these are shared with it, never the whole folder
    const empty = !hasText(r) || (r.tx && stateOf(r) === "new");
    if (!r.tx) r.tx = await S.backend.createText(S.folder.id, r.stem + ".transcript.md", TX.placeholder(r.audio.name, S.user?.email), MD);
    const voices = S.project.settings?.voice_library ? S.files.find((f) => f.name === VOICES) : null;
    const side = structuredClone((await sideOf(r)) || { app: "Rangnge", source: r.audio.name });
    side.version = 2;
    side.history = side.history || [];
    if (!side.history.some((x) => x.what === "uploaded")) side.history.unshift({ at: r.audio.createdTime || r.audio.modifiedTime, what: "uploaded", by: S.user?.email || "" });
    if (kept) side.history.push(event("earlier version kept", { file: kept }));
    side.order = {
      id: uuid(), engine: eng.email, mode, by: { name: S.user?.name || "", email: S.user?.email || "" },
      language: mode === "speakers" ? order.language || S.project.settings?.language || "id" : opts.language, speakers: opts.speakers, description: opts.description, recorded: opts.recorded,
      folder: S.folder.name, audio: { id: r.audio.id, name: r.audio.name, size: +r.audio.size || 0, mimeType: r.audio.mimeType },
      transcript_id: r.tx.id, project_id: S.projectFile?.id || null, voices_id: voices?.id || null, created: new Date().toISOString(),
    };
    delete side.request;
    side.status = { state: "queued", updated: new Date().toISOString() };
    side.history.push(event((again ? "sent again to " : "ordered from ") + eng.name));
    const json = JSON.stringify(side, null, 1);
    if (r.sc) await S.backend.updateText(r.sc.id, json, JSON_T);
    else r.sc = await S.backend.createText(S.folder.id, r.stem + ".rangnge.json", json, JSON_T);
    // 3. share first, and only then raise the flag the engine looks for: an order it cannot open helps nobody
    if (!isDemo()) for (const [id, role] of [[r.audio.id, "reader"], [r.tx.id, "writer"], [r.sc.id, "writer"], [S.projectFile?.id, "reader"], [voices?.id, "reader"]]) if (id) await S.backend.share(id, eng.email, role);
    await S.backend.setProperties(r.sc.id, { rangnge_engine: eng.email, rangnge_state: "queued", rangnge_empty: empty ? "1" : "0" });
    if (mode !== "speakers" && S.project.settings?.language !== opts.language) changeProject((p) => { p.settings = { ...p.settings, language: opts.language }; }).catch(() => {});
    toast(t("req_sent", { name: eng.name }), 5000);
    if (isDemo()) demoEngine(r);
    await refreshFiles();
    if (S.cur === r) { leaveRecording(); await openRec(r); } else renderList();
  } catch (e) { oops(e); }
}

async function cancelOrder(r) {
  if (!(await confirmSheet(t("cancel_order"), t("cancel_order_sub", { name: engine().name }), t("cancel_order"), t("keep_waiting")))) return;
  try {
    clearInterval(S.demoTimer);
    const email = (await sideOf(r))?.order?.engine;
    await S.backend.setProperties(r.sc.id, { rangnge_state: "cancelled" });
    await updateSide(r, (s) => { s.order = { ...s.order, id: uuid(), cancelled: true }; s.status = { state: "cancelled", updated: new Date().toISOString() }; s.history = [...(s.history || []), event("order cancelled")]; });
    if (email && !isDemo()) for (const id of [r.audio.id, r.tx?.id, r.sc.id].filter(Boolean)) await S.backend.unshare(id, email).catch(() => {});
    toast(t("cancelled"));
    await refreshFiles();
    if (S.cur === r) await openRec(r); else renderList();
  } catch (e) { oops(e, () => cancelOrder(r)); }
}

function demoEngine(r) {          // pretend laptop, so the flow can be seen in the demo
  let step = 0;
  const fake = S.backend.files.find((f) => f.id === r.sc.id), me = "Rangnge engine (PARADISAEA)", at = () => new Date().toISOString();
  clearInterval(S.demoTimer);
  S.demoTimer = setInterval(async () => {
    const side = JSON.parse(fake.content);
    if (++step === 2) {
      side.status = { state: "downloaded", engine: "PARADISAEA", updated: at() };
      side.history.push({ at: at(), what: "downloaded to the engine", by: me });
      fake.properties.rangnge_state = "downloaded";
    } else if (step === 4) {
      clearInterval(S.demoTimer);
      side.status = { state: "done", progress: 1, engine: "PARADISAEA", updated: at() };
      side.history.push({ at: at(), what: "transcribed", by: me }, { at: at(), what: "sent back to the user's Drive", by: me });
      side.result = { meta: { duration: 60, engine: "this computer" }, segments: [], voices: { "Speaker 1": { seconds: 30, sample: [0, 5] }, "Speaker 2": { seconds: 20, sample: [9, 14] } } };
      S.backend.files.find((f) => f.id === r.tx.id).content = `---\nsource: "${r.audio.name}"\nengine: this computer (demo)\nstatus: draft\n---\n\n# ${r.stem}\n\n[00:00:01] **Speaker 1:** (demo) Kata-kata dari mesin laptop muncul di sini.\n[00:00:09] **Speaker 2:** Lalu kamu memberi nama setiap suara.\n`;
      fake.properties.rangnge_state = "done";
    } else return;
    fake.content = JSON.stringify(side); fake.md5Checksum = String(Math.random());
    checkNow(true);
  }, 1300);
}

// ------------------------------------------------------------------ own key (OpenAI) in the browser
async function transcribeOwn() {
  const r = S.cur;
  if (!OWN.getKey()) { toast(t("key_missing"), 5000); return openSettings(); }
  if (isDemo()) return toast(t("own_demo"));
  const words = (S.project.vocabulary || []).filter(Boolean), names = new Set(profiles().map((p) => p.name));
  const lang = await new Promise((resolve) => {
    let answer = null;
    sheet((box, close) => {
      const sel = h("select", {}, ...LANGS.map(([k, v]) => h("option", { value: k, selected: k === (S.project.settings?.language || "id") }, v)));
      add(box, h("h2", {}, t("send_own")), h("p", { class: "small muted" }, t("own_explain")), OWN.isBig(+r.audio.size) ? h("p", { class: "small muted" }, t("too_big")) : null,
        h("label", { class: "field" }, h("span", {}, t("lang")), sel), hasText(r) ? h("p", { class: "small faint" }, t("resend_note")) : null,
        h("div", { class: "row end" }, h("button", { class: "btn ghost", onclick: close }, t("cancel")), h("button", { class: "btn star", onclick: () => { answer = sel.value; close(); } }, t("send_own"))));
    }, () => resolve(answer));
  });
  if (!lang) return;
  try {
    const vocab = words.filter((w) => !names.has(w));               // people's names are not sent along
    const blob = await S.backend.readBlob(r.audio.id, (p) => toast(t("fetching", { pct: Math.round(p * 100) }), 600000));
    const res = await OWN.transcribe(blob, r.audio.name, { lang, prompt: vocab.length ? "Istilah: " + vocab.join(", ") + "." : "",
      onPart: (i, n) => toast(t("own_working", { i, n }), 600000) });
    const d = TX.fromSegments(r.audio.name, res.segments, res.meta);
    TX.applyGlossary(d, S.project.glossary || []);
    const kept = await keepCopy(r), md = TX.serialize(d);
    if (r.tx) await S.backend.updateText(r.tx.id, md, MD);
    else r.tx = await S.backend.createText(S.folder.id, r.stem + ".transcript.md", md, MD);
    const side = { ...((await sideOf(r)) || {}), app: "Rangnge", version: 2, source: r.audio.name, result: { meta: res.meta, segments: res.segments, turns: [], voices: {} } };
    side.history = [...(side.history || []), ...(kept ? [event("earlier version kept", { file: kept })] : []), event("transcribed with an own key")];
    delete side.request; delete side.status;
    if (r.sc) { await S.backend.updateText(r.sc.id, JSON.stringify(side, null, 1), JSON_T); await S.backend.setProperties(r.sc.id, { rangnge_state: "done", rangnge_empty: "0" }); }
    else r.sc = await S.backend.createText(S.folder.id, r.stem + ".rangnge.json", JSON.stringify(side, null, 1), JSON_T);
    r.side = side;
    toast(t("own_done"), 6000);
    await refreshFiles();
    if (S.cur === r) { S.sess = null; await openRec(r); } else renderList();
  } catch (e) { oops(e); }
}

// ------------------------------------------------------------------ voices: who is speaking?
function openVoices() {
  const r = S.cur, voices = r.side?.result?.voices || {}, libOn = !!S.project.settings?.voice_library;
  const names = profiles().map((p) => p.name), used = new Set([...profiles().map((p) => p.code), ...names, ...Object.values(voices).map((v) => v.confirmed)].filter(Boolean));
  let k = 1;
  const nextCode = () => { let c; do c = "P" + String(k++).padStart(2, "0"); while (used.has(c)); used.add(c); return c; };
  sheet((box, close) => {
    const rows = {}, list = h("div", {});
    for (const [label, v] of Object.entries(voices)) {
      const code = /^P\d+$/.test(v.confirmed || "") ? v.confirmed : nextCode();
      const options = [...new Set([...names, v.confirmed].filter((n) => n && n !== code))];
      const sel = h("select", { "aria-label": label }, h("option", { value: code }, t("anon_opt", { code })), h("option", { value: "" }, "— " + t("notsure") + " —"),
        ...options.map((n) => h("option", { value: n }, n)), h("option", { value: "__new" }, t("new_speaker")));
      const choose = (n) => { if (n && ![...sel.options].some((o) => o.value === n)) sel.insertBefore(h("option", { value: n }, n), sel.lastChild); sel.value = n; before = n; };
      const sug = v.suggestion;
      // anonymous unless the person says otherwise; a voice known only by its code may keep that code
      let before = "";
      choose(v.confirmed || (sug && sug[2] === "strong" && TX.isAnonymousLabel(sug[0]) ? sug[0] : code));
      sel.onchange = async () => { if (sel.value !== "__new") { before = sel.value; return; } sel.value = before; const n = TX.cleanName(await askText(t("new_speaker_q"), t("save"), t("cancel"))); if (n) choose(n); };
      const rem = h("input", { type: "checkbox", checked: libOn && !!v.print, disabled: !(libOn && v.print) });
      rows[label] = { sel, rem };
      const hint = sug && !v.confirmed ? h("div", { class: "row small hint" }, t(sug[2] === "strong" ? "sounds_like" : "might_be", { name: sug[0], pct: Math.round(sug[1] * 100) }),
        sel.value !== sug[0] ? h("button", { class: "btn ghost sm", onclick: () => choose(sug[0]) }, t("use_name")) : null) : null;
      add(list, h("div", { class: "voice-row" },
        h("div", {}, h("div", { class: "row", style: { gap: "8px" } }, h("span", { class: "swatch", style: `--c:${colourOf(label)}` }), h("b", {}, label),
          h("span", { class: "small faint" }, fmtTs(v.seconds).slice(3))), hint),
        h("button", { class: "btn sm", onclick: () => seek((v.sample || [0])[0], true) }, icon("play"), t("listen")),
        h("div", { style: { gridColumn: "1 / -1" } }, sel),
        libOn && v.print ? h("label", { class: "small muted row check", style: { gridColumn: "1 / -1" } }, rem, t("remember")) : null));
    }
    add(box, h("h2", {}, t("who")), h("p", { class: "muted small" }, t("anon_explain")), list,
      h("div", { class: "row end" },
        h("button", { class: "btn ghost", onclick: close }, t("cancel")),
        h("button", { class: "btn green", onclick: () => { const picked = Object.fromEntries(Object.entries(rows).map(([l, x]) => [l, { name: x.sel.value, keep: x.rem.checked }])); close(); saveVoices(r, picked); } }, t("save"))));
  });
}

async function saveVoices(r, picked) {
  if (S.cur !== r || !S.sess) return;
  const voices = r.side.result.voices, map = {}, prints = [];
  for (const [label, { name, keep }] of Object.entries(picked)) {
    if (!name) continue;
    map[voices[label].confirmed || label] = name;
    map[label] ??= name;
    if (keep && voices[label].print) prints.push([name, voices[label].print]);
  }
  if (!Object.keys(map).length) return;
  change("voices", (d) => TX.renameSpeakers(d, map));
  try {
    await changeProject((p) => Object.values(picked).forEach((x) => addProfile(p, x.name)));
    await updateSide(r, (s) => {
      for (const [label, { name }] of Object.entries(picked)) if (name && s.result?.voices?.[label]) { s.result.voices[label].confirmed = name; delete s.result.voices[label].auto; }
      s.history = [...(s.history || []), event("voices named")];
    });
    if (S.project.settings?.voice_library && prints.length) {
      const f = S.files.find((x) => x.name === VOICES);
      const lib = f ? JSON.parse(await S.backend.readText(f.id)) : { app: "Rangnge", kind: "voice library", note: "Voiceprints are biometric data. Keep only with the speakers' consent.", people: {} };
      lib.people ||= {};
      for (const [name, print] of prints) {
        const p = lib.people[name] || (lib.people[name] = { prints: [], sources: [] });
        if ((p.sources || []).includes(r.audio.name)) { const i = p.sources.indexOf(r.audio.name); p.sources.splice(i, 1); p.prints.splice(i, 1); }   // naming twice is not two recordings
        p.prints = [...p.prints, print].slice(-6); p.sources = [...(p.sources || []), r.audio.name].slice(-6);
      }
      lib.updated = new Date().toISOString();
      if (f) await S.backend.updateText(f.id, JSON.stringify(lib), JSON_T);
      else S.files.push(await S.backend.createText(S.folder.id, VOICES, JSON.stringify(lib), JSON_T));
    }
    await S.sess?.save({ quiet: false });
    if (S.cur === r) renderDetail();
  } catch (e) { oops(e, () => saveVoices(r, picked)); }
}

// ------------------------------------------------------------------ details: properties + timeline
async function openDetails() {
  const r = S.cur;
  try { await sideOf(r); } catch (e) { return oops(e, openDetails); }
  const od = r.side?.order || {}, size = +r.audio.size || od.audio?.size || 0, dur = r.side?.result?.meta?.duration || duration();
  const voices = Object.entries(r.side?.result?.voices || {}), hist = [...(r.side?.history || [])].sort((a, b) => (Date.parse(a.at) || 0) - (Date.parse(b.at) || 0));
  const fmt = (iso) => { const d = new Date(iso); return isNaN(d) ? "" : d.toLocaleString(getLang() === "id" ? "id-ID" : "en-GB", { day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" }); };
  sheet((box, close) => add(box,
    h("span", { class: "eyebrow" }, t("details")), h("h2", { style: { margin: "4px 0 10px" } }, r.stem),
    od.description ? h("p", { class: "quip" }, "“" + od.description + "”") : null,
    h("dl", { class: "kv" }, ...[
      [t("recorded_on"), od.recorded], [t("ordered_by"), [od.by?.name, od.by?.email].filter(Boolean).join(" · ")], [t("file"), r.audio.name],
      [t("size"), size ? (size / 1048576).toFixed(1) + " MB" : ""], [t("length"), dur ? fmtTs(dur) : ""], [t("status"), t("st_" + stateOf(r))],
      [t("speakers"), voices.map(([l, v]) => v.confirmed || l).join(", ")]].flatMap(([k, v]) => [h("dt", {}, k), h("dd", {}, v || "—")])),
    h("h3", { style: { margin: "18px 0 6px" } }, t("timeline")),
    hist.length ? h("ol", { class: "timeline" }, ...hist.map((x) => h("li", {}, h("span", { class: "tiny faint mono" }, fmt(x.at)), h("div", {}, happened(x.what)), h("div", { class: "tiny faint" }, x.file || x.by || ""))))
      : h("p", { class: "small muted" }, t("no_history")),
    h("div", { class: "row end" }, h("button", { class: "btn", onclick: close }, t("close")))));
}

// ------------------------------------------------------------------ export
const DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document";
function exportMenu(e) {
  const r = S.cur, d = doc(), od = r.side?.order || {};
  menu(e, [
    { label: t("ex_docx"), run: () => download(r.stem + ".docx", docx({ title: d.title || r.stem, paras: TX.paragraphs(d),
      info: [[t("file"), r.audio.name], [t("recorded_on"), od.recorded], [t("length"), duration() ? fmtTs(duration()) : ""], [t("speakers"), [...new Set(d.lines.map((l) => l.spk).filter(Boolean))].join(", ")], [t("desc_short"), od.description]] }), DOCX) },
    { label: t("ex_txt"), run: () => download(r.stem + ".txt", TX.toText(d)) },
    { label: t("ex_srt"), run: () => download(r.stem + ".srt", TX.toSrt(d, duration(), segments())) },
    { label: t("ex_md"), run: () => download(r.stem + ".transcript.md", TX.serialize(d), MD) },
    "-",
    { label: t("ex_pseudo"), run: openAnonymous },
  ]);
}

/** Anonymous copy: names become codes, then the person checks what is left before anything is saved. */
function openAnonymous() {
  const r = S.cur, d = doc(), hide = new Set();
  sheet((box, close) => {
    const list = h("div", { class: "chips" }), more = h("input", { type: "text", placeholder: t("anon_more"), "aria-label": t("anon_more") }), view = h("div", { class: "peek small" });
    const make = () => TX.toPseudonymous(d, profiles(), [...hide]);
    const draw = () => {
      const res = make(), words = [...new Map([...[...hide].map((w) => [w, 0]), ...res.check.map((c) => [c.word, c.n])])];
      put(list, ...words.map(([w, n]) => h("button", { class: "pick", "aria-pressed": String(hide.has(w)), onclick: () => { hide.has(w) ? hide.delete(w) : hide.add(w); draw(); } }, w, n > 1 ? h("span", { class: "faint" }, " " + n) : null)));
      if (!words.length) put(list, h("span", { class: "small muted" }, t("anon_none")));
      put(view, ...res.paras.slice(0, 40).map((p) => h("p", {}, p.who ? h("b", {}, p.who + ": ") : null, p.text)));
    };
    const save = (kind) => () => {
      const res = make(), stem = TX.safeStem(r.stem, res.codes);
      if (kind === "docx") download(`${stem} (anonymous).docx`, docx({ title: res.title && stem === r.stem ? res.title : t("anon_title"), paras: res.paras }), DOCX);
      else download(`${stem} (anonymous).txt`, res.text);
      setTimeout(() => download(`${stem} (KEY - keep separately).csv`, "\uFEFF" + res.key, "text/csv"), 400);
      close(); toast(t("anon_saved"), 7000);
    };
    draw();
    add(box, h("h2", {}, t("anon_head")), h("p", { class: "small muted" }, t("anon_sub")), list,
      h("form", { class: "row", style: { marginTop: "10px" }, onsubmit: (e) => { e.preventDefault(); if (more.value.trim()) hide.add(more.value.trim()); more.value = ""; draw(); } }, h("div", { class: "grow" }, more), h("button", { class: "btn sm" }, t("hide"))),
      h("div", { class: "eyebrow", style: { margin: "16px 0 6px" } }, t("preview")), view,
      h("div", { class: "row end" }, h("button", { class: "btn ghost", onclick: close }, t("cancel")), h("button", { class: "btn", onclick: save("txt") }, ".txt"), h("button", { class: "btn green", onclick: save("docx") }, "Word")));
  });
}

// ------------------------------------------------------------------ speakers & glossary sheets
function openSpeakers() {
  const rows = profiles().map((p) => ({ ...p, was: p.name }));
  let library = !!S.project.settings?.voice_library;
  sheet((box, close) => {
    const tb = h("div", { class: "people" });
    const draw = () => put(tb, ...rows.map((p) => h("div", { class: "person" },
      h("input", { type: "color", value: p.colour, oninput: (e) => { p.colour = e.target.value; }, "aria-label": t("colour") }),
      h("input", { type: "text", value: p.name, placeholder: t("name"), "aria-label": t("name"), oninput: (e) => { p.name = e.target.value; } }),
      h("input", { type: "text", value: p.role || "", placeholder: t("role"), "aria-label": t("role"), oninput: (e) => { p.role = e.target.value; } }),
      h("input", { type: "text", value: p.code || "", placeholder: "P01", "aria-label": t("code"), oninput: (e) => { p.code = e.target.value.trim(); } }),
      h("button", { class: "btn ghost icon sm", "aria-label": t("remove"), onclick: () => { rows.splice(rows.indexOf(p), 1); draw(); } }, icon("x")))));
    draw();
    const lib = h("input", { type: "checkbox", checked: library, onchange: async () => {
      library = lib.checked && (await confirmSheet(t("vl_title"), t("vl_body"), t("vl_on"), t("cancel")));
      lib.checked = library;
    } });
    add(box, h("h2", {}, t("sp_title")), h("p", { class: "muted small" }, t("sp_sub")), tb,
      h("button", { class: "btn sm", style: { marginTop: "8px" }, onclick: () => { rows.push({ name: "", colour: COLOURS[rows.length % COLOURS.length] }); draw(); tb.lastChild.querySelector("input[type=text]").focus(); } }, "＋ " + t("sp_add")),
      h("div", { class: "card tight", style: { marginTop: "16px" } }, h("h3", {}, t("vl_title")), h("p", { class: "small muted" }, t("vl_body")),
        h("label", { class: "row small check" }, lib, t("vl_on")),
        S.files.some((f) => f.name === VOICES) ? h("button", { class: "btn ghost sm", onclick: forgetVoices }, t("vl_forget")) : null),
      h("div", { class: "row end" },
        h("button", { class: "btn ghost", onclick: close }, t("cancel")),
        h("button", { class: "btn green", onclick: async () => {
          const seen = new Set(), clean = [], map = {};
          for (const { was, ...p } of rows) { p.name = TX.cleanName(p.name); if (!p.name || seen.has(p.name)) continue; seen.add(p.name); clean.push(p); if (was && was !== p.name) map[was] = p.name; }
          close();
          try {
            await changeProject((p) => { p.speakers = clean; p.settings = { ...p.settings, voice_library: library }; });
            if (doc() && Object.keys(map).length) {                       // renaming a person renames them in the open transcript too
              change("voices", (d) => TX.renameSpeakers(d, map));
              await updateSide(S.cur, (s) => { let n = 0; for (const v of Object.values(s.result?.voices || {})) if (map[v.confirmed]) { v.confirmed = map[v.confirmed]; n++; } return n > 0; });
            }
            if (doc()) redrawLines();
          } catch (e) { oops(e); }
        } }, t("save"))));
  });
}
async function forgetVoices() {
  const f = S.files.find((x) => x.name === VOICES);
  try {
    const lib = JSON.parse(await S.backend.readText(f.id));
    sheet((box, close) => {
      const list = h("div", { class: "stack" });
      const draw = () => { const n = Object.keys(lib.people || {}); put(list, ...(n.length ? n.map((name) => h("div", { class: "spread" }, h("span", {}, name), h("button", { class: "btn sm", onclick: async () => {
        delete lib.people[name]; try { await S.backend.updateText(f.id, JSON.stringify(lib), JSON_T); draw(); } catch (e) { oops(e); } } }, t("forget")))) : [h("p", { class: "muted" }, t("vl_empty"))])); };
      draw();
      add(box, h("h2", {}, t("vl_forget")), h("p", { class: "small muted" }, t("vl_forget_sub")), list, h("div", { class: "row end" }, h("button", { class: "btn", onclick: close }, t("close"))));
    });
  } catch (e) { oops(e, forgetVoices); }
}

function openGlossary(first) {
  const rows = (S.project.glossary || []).map((r) => [...r]);
  if (Array.isArray(first)) rows.push(first);
  sheet((box, close) => {
    const tb = h("div", { class: "pairs" });
    const draw = () => put(tb, ...rows.map((r) => h("div", { class: "pair" },
      h("input", { type: "text", value: r[0], placeholder: t("heard"), "aria-label": t("heard"), oninput: (e) => { r[0] = e.target.value; } }), h("span", { class: "faint" }, "→"),
      h("input", { type: "text", value: r[1], placeholder: t("correct"), "aria-label": t("correct"), autofocus: r === first, oninput: (e) => { r[1] = e.target.value; } }),
      h("button", { class: "btn ghost icon sm", "aria-label": t("remove"), onclick: () => { rows.splice(rows.indexOf(r), 1); draw(); } }, icon("x")))));
    draw();
    const learned = doc() ? TX.learned(doc(), segments(), S.project.glossary || []) : [], ideas = h("div", { class: "chips" });
    const drawIdeas = () => put(ideas, ...learned.map((x) => h("button", { class: "pick", onclick: () => { learned.splice(learned.indexOf(x), 1); rows.push([x.heard, x.correct]); draw(); drawIdeas(); } }, "＋ ", x.heard, " → ", h("b", {}, x.correct), h("span", { class: "faint" }, ` ${x.n}×`))));
    drawIdeas();
    const finish = async (apply) => {
      const clean = rows.map(([a, b]) => [(a || "").trim(), (b || "").trim()]).filter(([a, b]) => a && b);
      close();
      try { await changeProject((p) => { p.glossary = clean; }); } catch (e) { return oops(e); }
      if (!apply || !doc()) return toast(t("gl_saved"));
      const n = change("replace", (d) => TX.applyGlossary(d, clean));
      toast(t("replaced_n", { n }), 6000, { label: t("undo"), run: undo });
    };
    add(box, h("h2", {}, t("glossary")), h("p", { class: "muted small" }, t("gl_sub")),
      learned.length ? h("div", { class: "card tight stack", style: { margin: "0 0 12px" } }, h("div", { class: "small" }, t("gl_learned")), ideas) : null, tb,
      h("button", { class: "btn sm", style: { marginTop: "8px" }, onclick: () => { rows.push(["", ""]); draw(); tb.lastChild.querySelector("input").focus(); } }, "＋ " + t("add")),
      h("div", { class: "row end" }, h("button", { class: "btn ghost", onclick: close }, t("cancel")),
        h("button", { class: "btn", onclick: () => finish(false) }, t("save")),
        doc() ? h("button", { class: "btn green", onclick: () => finish(true) }, t("gl_apply")) : null));
  });
}

// ------------------------------------------------------------------ settings
function openSettings() {
  sheet((box, close) => {
    const key = h("input", { type: "password", placeholder: OWN.getKey() ? "••••••••  " + t("key_is_saved") : "sk-…", autocomplete: "off", "aria-label": t("own_key_title") });
    const again = () => { close(); openSettings(); }, seg = (items) => h("div", { class: "seg" }, ...items.map(([label, on, run]) => h("button", { "aria-pressed": String(on), onclick: run }, label)));
    add(box, h("h2", {}, t("settings")), h("div", { class: "stack", style: { marginTop: "14px" } },
      h("div", { class: "spread" }, h("span", { class: "eyebrow" }, t("theme")), seg(["day", "night"].map((th) => [t(th), document.documentElement.dataset.theme === th, () => { chooseTheme(th); again(); }]))),
      h("div", { class: "spread" }, h("span", { class: "eyebrow" }, t("language")), seg(["en", "id"].map((l) => [l === "en" ? "English" : "Indonesia", getLang() === l, () => { setLang(l); S.folder ? renderProject() : renderTop(); again(); }]))),
      S.folder ? h("div", { class: "card tight stack" },
        h("div", { class: "eyebrow" }, t("folder")), h("div", {}, h("b", {}, S.folder.name)),
        S.folder.driveId ? h("div", { class: "small muted" }, t("in_shared_drive")) : null,
        h("div", { class: "row" },
          isDemo() ? null : h("button", { class: "btn sm", onclick: () => { close(); leaveRecording(); S.cur = null; chooseFolder(); } }, t("change_folder")),
          S.folder.webViewLink ? h("a", { class: "btn sm ghost", href: S.folder.webViewLink, target: "_blank", rel: "noopener" }, "Drive ↗") : null),
        isDemo() ? null : h("button", { class: "btn ghost sm", title: t("connect_existing_sub"), onclick: async () => {
          try { const got = await S.backend.picker({ mimeTypes: "application/json,text/markdown,text/plain", multi: true, title: t("connect_existing") }); if (got.length) { close(); leaveRecording(); S.cur = null; loadProject(); } } catch (e) { oops(e); } } }, t("connect_existing"))) : null,
      h("div", { class: "card tight stack" },
        h("h3", {}, t("own_key_title")), h("p", { class: "small muted" }, t("own_key_body")), h("p", { class: "small faint" }, t("own_key_warn")),
        h("div", { class: "row" }, h("div", { class: "grow" }, key),
          h("button", { class: "btn sm green", onclick: () => { if (!key.value.trim()) return key.focus(); OWN.setKey(key.value.trim()); toast(t("key_saved")); again(); } }, t("save")),
          OWN.getKey() ? h("button", { class: "btn sm ghost", onclick: () => { OWN.setKey(""); toast(t("key_removed")); again(); } }, t("remove")) : null)),
      CFG.engines.length ? h("div", { class: "card tight" }, h("span", { class: "eyebrow" }, t("engine_people")),
        h("dl", { class: "kv", style: { marginTop: "8px" } }, ...CFG.engines.flatMap((e) => [h("dt", {}, e.name), h("dd", {}, e.email)]))) : null,
      h("div", { class: "card tight" }, h("h3", {}, t("data_title")), h("p", { class: "small muted" }, t("data_body")), h("a", { class: "small", href: "privacy.html" }, t("privacy"))),
      h("div", { class: "spread" }, h("span", { class: "small faint" }, `${S.user?.email || ""} · Rangnge ${VERSION}`),
        h("button", { class: "btn", onclick: () => { close(); signOut(); } }, t("signout")))));
  });
}
async function signOut() {
  leaveRecording();
  await Promise.all([...unsaved].map((s) => s.save({ quiet: false })));
  if (unsaved.size && !(await confirmSheet(t("not_saved"), t("signout_unsaved"), t("signout"), t("cancel")))) return;
  for (const s of unsaved) s.drop();
  unsaved.clear(); renderNotice(); clearInterval(S.demoTimer);
  for (const u of S.audioUrls.values()) URL.revokeObjectURL(u);
  S.audioUrls.clear();
  S.backend.signOut();
  Object.assign(S, { user: null, folder: null, cur: null, recs: [], files: [], project: null });
  toast(t("signed_out")); boot();
}

// ------------------------------------------------------------------ start
if ("serviceWorker" in navigator && location.protocol === "https:") navigator.serviceWorker.register("sw.js").catch(() => {});
if (new URLSearchParams(location.search).has("demo")) signIn(new DemoBackend()); else boot();
