// Rangnge web app. Vanilla ES modules, no build step, no server: the person's Google Drive is the database.
import { t, getLang, setLang } from "./i18n.js";
import { h, icon, arcs, toast, sheet, confirmSheet, menu, fmtTs, download } from "./ui.js";
import * as TX from "./transcript.js";
import * as OWN from "./byok.js";
import { DriveBackend, FOLDER } from "./drive.js";
import { DemoBackend } from "./demo.js";

const CFG = Object.assign({ googleClientId: "", googleApiKey: "", googleAppId: "", engines: [] }, window.RANGNGE_CONFIG || {});
const AUDIO = /\.(mp3|wav|m4a|aac|ogg|opus|flac|wma|mp4|m4v|mov|webm|3gp|amr|mkv)$/i;
const PROJECT = "rangnge-project.json", VOICES = "rangnge-voices.json";
const COLOURS = ["#465A0C", "#DB8806", "#785E44", "#475B28", "#49546D", "#B3D56E", "#DFB044", "#8A6D9E", "#5E8C8A", "#A0522D"];
const LANGS = [["id", "Bahasa Indonesia"], ["jw", "Basa Jawa"], ["su", "Basa Sunda"], ["ms", "Bahasa Melayu"], ["en", "English"], ["auto", "Auto"]];

const S = {
  backend: null, user: null, folder: null, files: [], recs: [], project: null, projectFile: null,
  cur: null, doc: null, side: null, sideFile: null, txFile: null, audio: null, audioUrls: {},
  saveTimer: null, saveState: "saved", poll: null, demoClock: null, detailOpen: false,
};
const $view = () => document.getElementById("view");
const put = (el, ...kids) => el.replaceChildren(...kids.flat().filter((k) => k != null && k !== false));
const add = (el, ...kids) => el.append(...kids.flat().filter((k) => k != null && k !== false));
const engine = () => CFG.engines[0] || { name: "the laptop engine", email: "" };

// ------------------------------------------------------------------ theme
function applyTheme(th) {
  document.documentElement.dataset.theme = th;
  document.querySelector('meta[name="theme-color"]').content = th === "night" ? "#1F1B19" : "#F5F3EA";
  try { localStorage.setItem("rangnge.theme", th); } catch {}
}
applyTheme(localStorage.getItem("rangnge.theme") || (matchMedia("(prefers-color-scheme: dark)").matches ? "night" : "day"));

// ------------------------------------------------------------------ top bar
function renderTop() {
  const top = document.getElementById("top");
  put(top, 
    h("a", { class: "brand", href: "#", onclick: (e) => { e.preventDefault(); S.detailOpen = false; S.folder ? renderProject() : boot(); } },
      h("img", { src: "icons/icon-192.png", alt: "" }), h("b", {}, "Rangnge")),
    h("div", { class: "where grow" }, S.folder ? "· " + S.folder.name : ""),
    S.backend?.kind === "demo" ? h("span", { class: "chip sun" }, t("demo_badge")) : null,
    S.folder ? h("button", { class: "btn ghost icon", title: t("speakers"), "aria-label": t("speakers"), onclick: openSpeakers }, icon("people")) : null,
    h("button", { class: "btn ghost icon", title: t("theme"), "aria-label": t("theme"),
      onclick: () => applyTheme(document.documentElement.dataset.theme === "night" ? "day" : "night") }, icon(document.documentElement.dataset.theme === "night" ? "sun" : "moon")),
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
    h("div", { class: "row", style: { marginTop: "18px" } },
      h("div", { class: "seg", role: "group", "aria-label": t("language") },
        ...["en", "id"].map((l) => h("button", { "aria-pressed": String(getLang() === l), onclick: () => { setLang(l); boot(); } }, l === "en" ? "English" : "Indonesia")))),
  );
  put($view(), h("div", { class: "landing" }, card));
}

async function signIn(backend) {
  try {
    S.backend = backend;
    S.user = await backend.signIn();
    if (backend.kind === "demo") { S.folder = backend.root; return loadProject(); }
    const saved = JSON.parse(localStorage.getItem("rangnge.folder." + (S.user.email || "")) || "null");
    if (saved) {
      try { S.folder = await backend.getMeta(saved.id); return loadProject(); } catch { /* folder gone or no access */ }
    }
    chooseFolder();
  } catch (e) { toast(t("err_generic", { msg: e.message })); }
}

// ------------------------------------------------------------------ choose folder
function chooseFolder() {
  renderTop();
  const b = S.backend;
  const pick = async () => {
    const [f] = await b.picker({ folders: true, title: t("pick_folder") });
    if (f) setFolder(await b.getMeta(f.id));
  };
  const make = async () => setFolder(await b.createFolder("Rangnge"));
  put($view(), h("div", { class: "landing" }, h("div", { class: "card raised enter stack" },
    h("span", { class: "eyebrow" }, S.user?.email || ""),
    h("h2", {}, t("choose_title")), h("p", { class: "muted" }, t("choose_sub")),
    h("button", { class: "btn star", onclick: make }, icon("folder"), t("make_folder")),
    h("button", { class: "btn", onclick: pick }, icon("share"), t("pick_folder")),
    h("p", { class: "small faint" }, t("data_body")))));
}

function setFolder(f) {
  S.folder = f;
  try { localStorage.setItem("rangnge.folder." + (S.user.email || ""), JSON.stringify({ id: f.id, name: f.name })); } catch {}
  loadProject();
}

// ------------------------------------------------------------------ project
async function loadProject() {
  renderTop();
  put($view(), h("div", { class: "empty" }, arcs(64), t("opening")));
  try {
    S.files = await S.backend.list(S.folder.id);
    S.projectFile = S.files.find((f) => f.name === PROJECT) || null;
    if (S.projectFile) {
      try { S.project = JSON.parse(await S.backend.readText(S.projectFile.id)); } catch { S.project = null; }
    }
    if (!S.project) S.project = { app: "Rangnge", version: 1, glossary: [], vocabulary: [], speakers: [], settings: { voice_library: false, auto_assign_voices: false } };
    if (!S.projectFile && S.backend.kind !== "demo") {
      S.projectFile = await S.backend.createText(S.folder.id, PROJECT, JSON.stringify(S.project, null, 1), "application/json");
    }
    await groupRecordings();
    renderProject();
    startPolling();
  } catch (e) {
    toast(t("err_generic", { msg: e.message }));
    if (e.status === 404 || e.status === 403) chooseFolder();
  }
}

async function saveProject() {
  S.project.updated = new Date().toISOString();
  if (S.projectFile) await S.backend.updateText(S.projectFile.id, JSON.stringify(S.project, null, 1), "application/json");
}

const profiles = () => (S.project.speakers || []).filter((p) => p.name).map((p, i) => ({ ...p, colour: p.colour || COLOURS[i % COLOURS.length] }));
function colourOf(name) {
  const p = profiles().find((x) => x.name === name);
  if (p) return p.colour;
  const m = /^Speaker (\d+)$/.exec(name || "");
  return m ? COLOURS[(+m[1] - 1) % COLOURS.length] : COLOURS[[...(name || "")].reduce((a, c) => a + c.charCodeAt(0), 0) % COLOURS.length];
}
function addProfile(name) {
  if (!name || profiles().some((p) => p.name === name)) return;
  S.project.speakers = [...(S.project.speakers || []), { name, colour: COLOURS[(S.project.speakers || []).length % COLOURS.length] }];
}

async function groupRecordings() {
  const byName = Object.fromEntries(S.files.map((f) => [f.name, f]));
  const recs = [];
  for (const f of S.files) {
    if (!AUDIO.test(f.name) || f.mimeType === FOLDER) continue;
    const stem = f.name.replace(/\.[^.]+$/, "");
    recs.push({ stem, audio: f, tx: byName[stem + ".transcript.md"] || null, sc: byName[stem + ".rangnge.json"] || null, side: null });
  }
  await Promise.all(recs.map(async (r) => { if (r.sc) { try { r.side = JSON.parse(await S.backend.readText(r.sc.id)); } catch { r.side = null; } } }));
  recs.sort((a, b) => (b.audio.modifiedTime || "").localeCompare(a.audio.modifiedTime || ""));
  S.recs = recs;
}

function stateOf(r) {
  const st = r.side?.status?.state;
  if (["queued", "downloaded", "working", "failed"].includes(st)) return st;
  return r.tx ? "done" : "new";
}

// ------------------------------------------------------------------ main screen
function renderProject() {
  renderTop();
  const list = h("div", { class: "list-pane card tight" });
  const detail = h("div", { class: "detail-pane", id: "detail" });
  const split = h("div", { class: "split" + (S.detailOpen ? " detail-open" : "") }, list, detail);
  put($view(), split);
  renderList(list);
  if (S.cur && S.recs.find((r) => r.stem === S.cur.stem)) renderDetail();
  else put(detail, h("div", { class: "card empty" }, arcs(70), h("p", {}, S.recs.length ? t("select_one") : t("none_yet"))));
}

function renderList(box) {
  const input = h("input", { type: "file", accept: "audio/*,video/*", multiple: true, hidden: true, onchange: (e) => uploadFiles([...e.target.files]) });
  const drop = h("div", { class: "drop", tabindex: "0", role: "button", onclick: () => input.click(),
    onkeydown: (e) => (e.key === "Enter" || e.key === " ") && input.click(),
    ondragover: (e) => { e.preventDefault(); drop.classList.add("over"); }, ondragleave: () => drop.classList.remove("over"),
    ondrop: (e) => { e.preventDefault(); drop.classList.remove("over"); uploadFiles([...e.dataTransfer.files].filter((f) => AUDIO.test(f.name))); } },
    icon("upload"), " ", t("drop"));
  const items = S.recs.map((r) => {
    const st = stateOf(r);
    const dot = { done: "done", queued: "wait", downloaded: "wait", working: "wait", failed: "fail" }[st] || "";
    const sub = st === "working" ? `${t("st_working")} · ${Math.round((r.side.status.progress || 0) * 100)}%` : t("st_" + (st === "new" ? "new" : st));
    return h("button", { class: "rec", "aria-current": String(S.cur?.stem === r.stem), onclick: () => openRec(r.stem) },
      h("span", { class: "dot " + dot }), h("span", { class: "grow" }, h("div", { class: "name" }, r.stem), h("div", { class: "sub" }, sub)));
  });
  put(box, 
    h("div", { class: "spread", style: { padding: "4px 4px 10px" } }, h("span", { class: "eyebrow" }, t("recordings") + ` · ${S.recs.length}`),
      S.backend.kind !== "demo" ? h("button", { class: "btn ghost sm", onclick: pickExisting }, t("add_existing")) : null),
    drop, input, h("div", { style: { marginTop: "8px" } }, ...items));
}

async function uploadFiles(files) {
  for (const f of files) {
    try {
      toast(t("uploading", { name: f.name, pct: 0 }), 60000);
      const up = await S.backend.upload(S.folder.id, f, (p) => toast(t("uploading", { name: f.name, pct: Math.round(p * 100) }), 60000));
      S.files.push(up);
      toast(t("uploaded", { name: f.name }));
    } catch (e) { toast(t("err_generic", { msg: e.message })); }
  }
  await groupRecordings();
  renderProject();
}

async function pickExisting() {
  const got = await S.backend.picker({ mimeTypes: "audio/mpeg,audio/mp4,audio/wav,audio/x-wav,audio/x-m4a,audio/ogg,audio/webm,video/mp4", multi: true, title: t("add_existing") });
  if (got.length) await loadProject();
}

// ------------------------------------------------------------------ one recording
async function openRec(stem) {
  stopAudio();
  S.cur = S.recs.find((r) => r.stem === stem);
  S.detailOpen = true;
  S.doc = null; S.side = S.cur.side; S.txFile = S.cur.tx; S.sideFile = S.cur.sc; S.editLogged = false;
  renderProject();
  if (S.txFile && stateOf(S.cur) === "done") {
    try { S.doc = TX.parse(await S.backend.readText(S.txFile.id)); } catch (e) { toast(t("err_generic", { msg: e.message })); }
  }
  renderDetail();
}

function doubtSet() {
  const segs = S.side?.result?.segments || [];
  return new Set(segs.filter((s) => {
    const w = (s.words || []).map((x) => x[3]).filter((x) => x != null);
    const mean = w.length ? w.reduce((a, b) => a + b, 0) / w.length : 1;
    return mean < 0.55 || (s.avg_logprob ?? 0) < -1 || (s.no_speech_prob ?? 0) > 0.6;
  }).map((s) => Math.floor(s.start)));
}

function renderDetail() {
  const box = document.getElementById("detail");
  if (!box || !S.cur) return;
  const r = S.cur, st = stateOf(r), eng = engine();
  const head = h("div", { class: "card raised" },
    h("div", { class: "spread" },
      h("button", { class: "btn ghost sm only-phone", onclick: () => { S.detailOpen = false; renderProject(); } }, icon("left"), t("back")),
      h("span", { class: "eyebrow" }, r.audio.name), saveBadge()),
    h("h2", { style: { margin: "6px 0 12px" } }, r.stem),
    playerEl(),
  );
  const parts = [head];

  if (WAITING.includes(st)) {
    const pct = Math.round((r.side.status.progress || 0) * 100);
    const steps = ["queued", "downloaded", "done"];
    const at = st === "working" ? 1 : steps.indexOf(st);
    parts.push(h("div", { class: "card empty" }, arcs(70),
      h("h3", {}, t(st === "queued" ? "waiting_title" : "on_engine_title", { name: eng.name })),
      h("p", { class: "muted" }, st === "working" ? t("working_sub", { name: r.side.status.engine || eng.name, pct }) : t(st === "queued" ? "waiting_sub" : "on_engine_sub", { name: eng.name })),
      h("div", { class: "steps" }, ...[t("step_sent"), t("step_engine", { name: eng.name }), t("step_back")].map((lbl, i) =>
        h("span", { class: "step" + (i < at + 1 ? " on" : "") + (i === at + 1 ? " next" : "") }, lbl))),
      h("button", { class: "btn ghost sm", style: { marginTop: "12px" }, onclick: openDetails }, t("details"))));
  } else if (st === "failed") {
    parts.push(h("div", { class: "card stack" }, h("h3", {}, t("failed_title")), h("p", { class: "muted small" }, r.side.status.message || ""), actionButtons(true)));
  } else if (!S.doc) {
    parts.push(h("div", { class: "card empty stack" }, arcs(70), h("h3", {}, t("no_transcript")), h("p", { class: "muted" }, t("no_transcript_sub")), actionButtons(true)));
  } else {
    const voices = S.side?.result?.voices || {};
    const pending = Object.entries(voices).filter(([, v]) => !v.confirmed);
    const auto = Object.values(voices).filter((v) => v.auto).map((v) => v.confirmed);
    if (pending.length) parts.push(h("div", { class: "banner" }, h("div", { class: "grow" }, h("b", {}, t("voices_pending", { n: pending.length })), h("div", { class: "small muted" }, t("voices_pending_sub"))),
      h("button", { class: "btn star sm", onclick: openVoices }, t("who"))));
    else if (auto.length) parts.push(h("div", { class: "banner green" }, h("div", { class: "grow small" }, t("voices_auto", { names: auto.join(", ") })),
      h("button", { class: "btn sm", onclick: openVoices }, t("who"))));
    parts.push(h("div", { class: "row" },
      h("button", { class: "btn sm", onclick: (e) => exportMenu(e) }, icon("download"), t("export")),
      h("button", { class: "btn sm", onclick: openGlossary }, icon("book"), t("glossary")),
      h("button", { class: "btn sm", onclick: openDetails }, t("details")),
      Object.keys(voices).length ? null : h("button", { class: "btn sm", onclick: () => sendToEngine("speakers") }, icon("people"), t("find_speakers", { name: eng.name })),
      h("span", { class: "grow" }),
      h("button", { class: "btn ghost sm", onclick: (e) => menu(e.clientX, e.clientY, [
        { label: t("resend", { name: eng.name }), run: () => sendToEngine("full") },
        { label: t("send_own"), run: transcribeOwn }]) }, "…")));
    parts.push(transcriptEl());
  }
  put(box, ...parts);
}

function actionButtons(primary) {
  const eng = engine();
  return h("div", { class: "row", style: { justifyContent: "center" } },
    h("button", { class: primary ? "btn star" : "btn", onclick: () => sendToEngine("full") }, icon("laptop"), t("send_engine", { name: eng.name })),
    h("button", { class: "btn", onclick: transcribeOwn }, icon("key"), t("send_own")));
}

function saveBadge() {
  const lbl = { saved: t("saved"), saving: t("saving"), dirty: t("unsaved") }[S.saveState];
  return h("span", { class: "chip" + (S.saveState === "saved" ? "" : " sun"), id: "savebadge" }, S.saveState === "saved" ? icon("check") : null, lbl);
}
function setSave(st) {
  S.saveState = st;
  const old = document.getElementById("savebadge");
  if (old) old.replaceWith(saveBadge());
}

// ------------------------------------------------------------------ player
function playerEl() {
  const r = S.cur;
  const dur = () => (S.audio && isFinite(S.audio.duration) ? S.audio.duration : (r.audio.duration || S.side?.result?.meta?.duration || 0));
  const playBtn = h("button", { class: "btn green icon play", "aria-label": t("play") }, icon("play"));
  const time = h("span", { class: "small muted mono", style: { minWidth: "130px" } }, "00:00:00");
  const fill = h("div", { class: "fill" }), knob = h("div", { class: "knob" });
  const scrub = h("div", { class: "scrub", role: "slider", "aria-label": "position", tabindex: "0" }, h("div", { class: "track" }), fill, knob);
  const speed = h("select", { style: { width: "auto", minHeight: "36px" }, "aria-label": "speed", onchange: (e) => { if (S.audio) S.audio.playbackRate = +e.target.value; } },
    ...[0.5, 0.75, 1, 1.25, 1.5, 2].map((v) => h("option", { value: v, selected: v === 1 }, v + "×")));
  const follow = h("input", { type: "checkbox", checked: true, id: "follow" });

  const now = () => (S.audio ? S.audio.currentTime : S.demoClock?.t || 0);
  const draw = () => {
    const d = dur() || 1, p = Math.min(1, now() / d);
    fill.style.width = p * 100 + "%"; knob.style.left = p * 100 + "%";
    time.textContent = `${fmtTs(now())} / ${fmtTs(dur())}`;
    const playing = S.audio ? !S.audio.paused : !!S.demoClock?.on;
    put(playBtn, icon(playing ? "pause" : "play"));
    highlight(now(), follow.checked && playing);
  };
  S.drawPlayer = draw;
  setTimeout(() => {
    const d = dur();
    if (d) for (const s of doubtSet()) scrub.append(h("i", { class: "mark", style: { left: (s / d) * 100 + "%" }, title: t("doubt_tip") }));
  }, 0);

  playBtn.onclick = () => togglePlay();
  const seekAt = (e) => { const b = scrub.getBoundingClientRect(); seek(Math.max(0, Math.min(1, (e.clientX - b.left) / b.width)) * (dur() || 0)); };
  scrub.onpointerdown = (e) => { scrub.setPointerCapture(e.pointerId); seekAt(e); scrub.onpointermove = seekAt; };
  scrub.onpointerup = () => { scrub.onpointermove = null; };
  scrub.onkeydown = (e) => { if (e.key === "ArrowLeft") seek(now() - 5); if (e.key === "ArrowRight") seek(now() + 5); };
  draw();
  return h("div", { class: "player" },
    scrub,
    h("div", { class: "controls" },
      h("button", { class: "btn ghost icon", "aria-label": t("back5"), title: t("back5"), onclick: () => seek(now() - 5) }, icon("back")),
      playBtn,
      h("button", { class: "btn ghost icon", "aria-label": t("fwd5"), title: t("fwd5"), onclick: () => seek(now() + 5) }, icon("fwd")),
      time, h("span", { class: "grow" }), speed,
      h("label", { class: "small muted row", style: { gap: "6px" } }, follow, t("follow"))));
}

async function ensureAudio() {
  if (S.audio || !S.cur) return !!S.audio;
  if (S.backend.kind === "demo") {
    S.demoClock = S.demoClock || { t: 0, on: false, timer: null };
    return false;
  }
  let url = S.audioUrls[S.cur.stem];
  if (!url) {
    toast(t("fetching"), 60000);
    const blob = await S.backend.readBlob(S.cur.audio.id);
    url = S.audioUrls[S.cur.stem] = URL.createObjectURL(blob);
    document.querySelector(".toast")?.remove();
  }
  S.audio = new Audio(url);
  S.audio.preload = "auto";
  S.audio.ontimeupdate = () => S.drawPlayer && S.drawPlayer();
  S.audio.onplay = S.audio.onpause = S.audio.onloadedmetadata = () => S.drawPlayer && S.drawPlayer();
  return true;
}

async function togglePlay() {
  const real = await ensureAudio();
  if (real) { S.audio.paused ? S.audio.play() : S.audio.pause(); return; }
  const c = S.demoClock;                       // demo: a pretend clock, so following lines can be tried
  c.on = !c.on;
  clearInterval(c.timer);
  if (c.on) c.timer = setInterval(() => { c.t += 0.25; S.drawPlayer && S.drawPlayer(); }, 250);
  S.drawPlayer && S.drawPlayer();
}
async function seek(sec, play = false) {
  const real = await ensureAudio();
  sec = Math.max(0, sec);
  if (real) { S.audio.currentTime = sec; if (play) S.audio.play(); }
  else { S.demoClock.t = sec; if (play && !S.demoClock.on) togglePlay(); }
  S.drawPlayer && S.drawPlayer();
}
function stopAudio() {
  if (S.audio) { S.audio.pause(); S.audio = null; }
  if (S.demoClock) { clearInterval(S.demoClock.timer); S.demoClock = null; }
}

let lastNow = -1;
function highlight(sec, scroll) {
  const rows = document.querySelectorAll(".line");
  if (!rows.length || !S.doc) return;
  let idx = -1;
  for (let i = 0; i < S.doc.lines.length; i++) if (S.doc.lines[i].t <= sec + 0.2) idx = i; else break;
  if (idx === lastNow) return;
  lastNow = idx;
  rows.forEach((row, i) => row.classList.toggle("now", i === idx && sec > 0));
  if (scroll && idx >= 0 && document.activeElement?.classList?.contains("text") !== true) rows[idx].scrollIntoView({ block: "center", behavior: "smooth" });
}

// ------------------------------------------------------------------ transcript editor
function transcriptEl() {
  const doubt = doubtSet();
  const front = S.doc.front.filter((f) => /^(transcribed|engine|model|language|duration):/.test(f)).join(" · ");
  lastNow = -1;
  return h("div", { class: "card" },
    h("div", { class: "front", style: { marginBottom: "8px" } }, front),
    h("div", { class: "transcript" }, ...S.doc.lines.map((l, i) => lineEl(l, i, doubt.has(Math.floor(l.t))))));
}

function lineEl(l, i, doubt) {
  const text = h("div", { class: "text", contenteditable: "plaintext-only", spellcheck: "false", "data-i": i, title: doubt ? t("doubt_tip") : null });
  text.textContent = l.text;
  text.oninput = () => { S.doc.lines[i].text = text.textContent; scheduleSave(); };
  if (text.contentEditable !== "plaintext-only") text.contentEditable = "true";
  const spk = h("button", { class: "spk" + (l.spk ? "" : " none"), style: l.spk ? `--c:${colourOf(l.spk)};background:${colourOf(l.spk)}${document.documentElement.dataset.theme === "night" ? "55" : "22"}` : "",
    onclick: (e) => speakerMenu(e, i) }, l.spk || "＋");
  const row = h("div", { class: "line" + (doubt ? " doubt" : "") },
    h("button", { class: "ts", onclick: () => seek(l.t, true), title: t("play") }, fmtTs(l.t)),
    h("div", { class: "body" }, spk, text));
  row.oncontextmenu = (e) => {
    e.preventDefault();
    menu(e.clientX, e.clientY, [{ label: t("copy_quote"), run: () => { navigator.clipboard?.writeText(TX.quote(S.doc, S.doc.lines[i], S.cur.audio.name)); toast(t("copied")); } }]);
  };
  return row;
}

function speakerMenu(e, i) {
  const names = [...new Set([...profiles().map((p) => p.name), ...S.doc.lines.map((l) => l.spk).filter(Boolean)])];
  menu(e.clientX, e.clientY, [
    ...names.map((n) => ({ label: n, swatch: colourOf(n), run: () => setSpeaker(i, n) })),
    "-",
    { label: t("new_speaker"), run: () => { const n = prompt(t("new_speaker_q")); if (n && n.trim()) { addProfile(n.trim()); saveProject(); setSpeaker(i, n.trim()); } } },
    { label: t("remove_speaker"), run: () => setSpeaker(i, null) },
  ]);
}
function setSpeaker(i, name) {
  S.doc.lines[i].spk = name;
  scheduleSave(0);
  renderDetail();
}

function scheduleSave(ms = 1500) {
  setSave("dirty");
  clearTimeout(S.saveTimer);
  S.saveTimer = setTimeout(saveTranscript, ms);
}
async function saveTranscript() {
  if (!S.doc || !S.txFile) return;
  setSave("saving");
  try {
    await S.backend.updateText(S.txFile.id, TX.serialize(S.doc), "text/markdown");
    setSave("saved");
    if (!S.editLogged && S.cur) { S.editLogged = true; logEvent(S.cur, "edited in the web app"); }
  } catch (e) { setSave("dirty"); toast(t("err_generic", { msg: e.message })); }
}
addEventListener("beforeunload", (e) => { if (S.saveState !== "saved") { e.preventDefault(); e.returnValue = ""; } });

// ------------------------------------------------------------------ engine request (the laptop)
const WAITING = ["queued", "downloaded", "working"];
const uuid = () => (crypto.randomUUID ? crypto.randomUUID() : Date.now().toString(36) + Math.random().toString(36).slice(2));
const event = (what, extra = {}) => ({ at: new Date().toISOString(), what, by: S.user?.email || "", ...extra });

async function sendToEngine(mode = "full") {
  const eng = engine(), r = S.cur;
  if (!eng.email && S.backend.kind !== "demo") return toast(t("no_engine"));
  const again = !!r.side?.order;
  // 1. what the engine should know (the person fills this in)
  const opts = await new Promise((resolve) => sheet((box, close) => {
    const lang = h("select", {}, ...LANGS.map(([k, v]) => h("option", { value: k, selected: k === (r.side?.order?.language || S.project.settings?.language || "id") }, v)));
    const ppl = h("select", {}, h("option", { value: "auto" }, t("auto")), ...[1, 2, 3, 4, 5, 6, 7, 8].map((n) => h("option", { value: n }, n)),
      h("option", { value: "none" }, t("no_voices")));
    const desc = h("textarea", { rows: 3, placeholder: t("desc_ph") });
    desc.value = r.side?.order?.description || "";
    const date = h("input", { type: "date", value: r.side?.order?.recorded || (r.audio.createdTime || r.audio.modifiedTime || "").slice(0, 10) });
    add(box, h("h2", {}, mode === "speakers" ? t("find_speakers", { name: eng.name }) : t(again ? "resend" : "send_engine", { name: eng.name })),
      h("p", { class: "small muted" }, t("order_explain", { name: eng.name })),
      h("div", { class: "stack", style: { marginTop: "12px" } },
        mode === "speakers" ? null : h("div", { class: "field" }, h("label", {}, t("lang")), lang),
        h("div", { class: "field" }, h("label", {}, t("people")), ppl),
        h("div", { class: "field" }, h("label", {}, t("recorded_on")), date),
        h("div", { class: "field" }, h("label", {}, t("desc")), desc)),
      again ? h("p", { class: "small faint" }, t("resend_note")) : null,
      h("div", { class: "row", style: { justifyContent: "flex-end", marginTop: "16px" } },
        h("button", { class: "btn ghost", onclick: () => { close(); resolve(null); } }, t("cancel")),
        h("button", { class: "btn star", onclick: () => { close(); resolve({ language: lang.value, speakers: ppl.value, description: desc.value.trim(), recorded: date.value }); } },
          t(again ? "resend" : "send_engine", { name: eng.name }))));
  }));
  if (!opts) return;
  // 2. the files the engine will need: only these are shared with it, never the whole folder
  try {
    if (!r.tx) r.tx = await S.backend.createText(S.folder.id, r.stem + ".transcript.md", TX.placeholder(r.audio.name, S.user?.email), "text/markdown");
    const voices = S.project.settings?.voice_library ? S.files.find((f) => f.name === VOICES) : null;
    const side = r.side || { app: "Rangnge", version: 2, source: r.audio.name, history: [] };
    side.version = 2;
    side.history = side.history || [];
    if (!side.history.some((x) => x.what === "uploaded")) side.history.unshift({ at: r.audio.createdTime || r.audio.modifiedTime, what: "uploaded", by: S.user?.email || "" });
    side.order = {
      id: uuid(), engine: eng.email, mode, by: { name: S.user?.name || "", email: S.user?.email || "" },
      language: opts.language, speakers: opts.speakers, description: opts.description, recorded: opts.recorded,
      folder: S.folder.name, audio: { id: r.audio.id, name: r.audio.name, size: +r.audio.size || 0, mimeType: r.audio.mimeType },
      transcript_id: r.tx.id, project_id: S.projectFile?.id || null, voices_id: voices?.id || null, created: new Date().toISOString(),
    };
    delete side.request;
    side.status = { state: "queued", updated: new Date().toISOString() };
    side.history.push(event(again ? "sent again to " + eng.name : "ordered from " + eng.name));
    if (r.sc) await S.backend.updateText(r.sc.id, JSON.stringify(side, null, 1), "application/json");
    else r.sc = await S.backend.createText(S.folder.id, r.stem + ".rangnge.json", JSON.stringify(side, null, 1), "application/json");
    await S.backend.setProperties(r.sc.id, { rangnge_engine: eng.email, rangnge_state: "queued" });
    if (S.backend.kind !== "demo") {
      const share = [[r.audio.id, "reader"], [r.tx.id, "writer"], [r.sc.id, "writer"], [S.projectFile?.id, "reader"], [voices?.id, "reader"]];
      for (const [id, role] of share) if (id) await S.backend.share(id, eng.email, role);
    }
    r.side = side;
    if (S.project.settings?.language !== opts.language && mode !== "speakers") { S.project.settings = { ...S.project.settings, language: opts.language }; saveProject(); }
    toast(t("req_sent", { name: eng.name }), 5000);
    if (S.backend.kind === "demo") demoEngine(r);
    S.files = await S.backend.list(S.folder.id);
    await groupRecordings();
    S.cur = S.recs.find((x) => x.stem === r.stem);
    renderProject();
    startPolling();
  } catch (e) { toast(t("err_generic", { msg: e.message }), 8000); }
}

async function logEvent(r, what) {           // add a line to the order's timeline (only if it has an order file)
  if (!r?.sc || !r.side) return;
  r.side.history = [...(r.side.history || []), event(what)];
  try { await S.backend.updateText(r.sc.id, JSON.stringify(r.side, null, 1), "application/json"); } catch {}
}

function startPolling() {
  clearInterval(S.poll);
  const busy = () => S.recs.some((r) => WAITING.includes(stateOf(r)));
  if (!busy()) return;
  S.poll = setInterval(async () => {
    let changed = false;
    for (const r of S.recs.filter((x) => WAITING.includes(stateOf(x)))) {
      try {
        const side = JSON.parse(await S.backend.readText(r.sc.id));
        if (JSON.stringify(side.status) !== JSON.stringify(r.side?.status)) { r.side = side; changed = true; }
      } catch {}
    }
    if (changed) {
      if (S.cur && stateOf(S.cur) === "done") { await openRec(S.cur.stem); } else renderProject();
    }
    if (!busy()) clearInterval(S.poll);
  }, S.backend.kind === "demo" ? 1500 : 30000);
}

function demoEngine(r) {          // pretend laptop, so the flow can be seen in the demo
  let p = 0;
  const fake = S.backend.files.find((f) => f.id === r.sc.id);
  const tick = setInterval(() => {
    p += 0.34;
    const side = JSON.parse(fake.content);
    if (p > 0.3 && p < 0.4) {
      side.status = { state: "downloaded", engine: "PARADISAEA", updated: new Date().toISOString() };
      side.history = [...(side.history || []), { at: new Date().toISOString(), what: "downloaded to the engine", by: "Rangnge engine (PARADISAEA)" }];
      fake.content = JSON.stringify(side);
      return;
    }
    if (p >= 1) {
      clearInterval(tick);
      side.status = { state: "done", progress: 1, engine: "PARADISAEA", updated: new Date().toISOString() };
      side.history = [...(side.history || []), { at: new Date().toISOString(), what: "transcribed", by: "Rangnge engine (PARADISAEA)" }, { at: new Date().toISOString(), what: "sent back to the user's Drive", by: "Rangnge engine (PARADISAEA)" }];
      side.result = { meta: { duration: 60, engine: "this computer" }, segments: [], voices: { "Speaker 1": { seconds: 30, sample: [0, 5] }, "Speaker 2": { seconds: 20, sample: [9, 14] } } };
      const tx = S.backend.files.find((f) => f.id === r.tx.id);
      tx.content = `---\nsource: "${r.audio.name}"\nengine: this computer (demo)\nstatus: draft\n---\n\n# ${r.stem}\n\n[00:00:01] **Speaker 1:** (demo) Kata-kata dari mesin laptop muncul di sini.\n[00:00:09] **Speaker 2:** Lalu kamu memberi nama setiap suara.\n`;
    }
    fake.content = JSON.stringify(side);
  }, 1300);
}

// ------------------------------------------------------------------ own key (OpenAI) in the browser
async function transcribeOwn() {
  if (!OWN.getKey()) { toast(t("key_missing")); return openSettings(); }
  const r = S.cur;
  if (S.backend.kind === "demo") return toast(t("own_done"));
  if (OWN.isBig(+r.audio.size) && !(await confirmSheet(t("send_own"), t("too_big"), t("send_own"), t("cancel")))) return;
  try {
    const blob = await S.backend.readBlob(r.audio.id);
    const vocab = (S.project.vocabulary || []).concat(profiles().map((p) => p.name));
    const lang = S.project.settings?.language || "id";
    const res = await OWN.transcribe(blob, r.audio.name, { lang, prompt: vocab.length ? "Istilah: " + vocab.join(", ") + "." : "",
      onPart: (i, n) => toast(t("own_working", { i, n }), 600000) });
    const doc = TX.fromSegments(r.audio.name, res.segments, res.meta);
    TX.applyGlossary(doc, S.project.glossary || []);
    const md = TX.serialize(doc);
    if (r.tx) await S.backend.updateText(r.tx.id, md, "text/markdown");
    else r.tx = await S.backend.createText(S.folder.id, r.stem + ".transcript.md", md, "text/markdown");
    const side = { ...(r.side || {}), app: "Rangnge", version: 1, source: r.audio.name, result: { meta: res.meta, segments: res.segments, turns: [], voices: {} } };
    delete side.request; delete side.status;
    if (r.sc) await S.backend.updateText(r.sc.id, JSON.stringify(side, null, 1), "application/json");
    else r.sc = await S.backend.createText(S.folder.id, r.stem + ".rangnge.json", JSON.stringify(side, null, 1), "application/json");
    r.side = side;
    toast(t("own_done"), 6000);
    S.files = await S.backend.list(S.folder.id);
    await groupRecordings();
    await openRec(r.stem);
  } catch (e) { toast(t("err_generic", { msg: e.message }), 8000); }
}

// ------------------------------------------------------------------ voices: who is speaking?
async function openVoices() {
  const voices = S.side?.result?.voices || {};
  const libOn = !!S.project.settings?.voice_library;
  const names = profiles().map((p) => p.name);
  const used = new Set([...profiles().map((p) => p.code), ...names].filter(Boolean));
  let k = 1;
  const nextCode = () => { while (used.has("P" + String(k).padStart(2, "0"))) k++; const c = "P" + String(k).padStart(2, "0"); used.add(c); return c; };
  sheet((box, close) => {
    const rows = {};
    const list = h("div", {});
    for (const [label, v] of Object.entries(voices)) {
      const code = v.confirmed && /^P\d+$/.test(v.confirmed) ? v.confirmed : nextCode();
      const sel = h("select", {}, h("option", { value: code }, t("anon_opt", { code })), h("option", { value: "" }, "— " + t("notsure") + " —"),
        ...names.filter((n) => n !== code).map((n) => h("option", { value: n }, n)), h("option", { value: "__new" }, t("new_speaker")));
      const sug = v.suggestion;
      const cur = v.confirmed || (sug && sug[2] === "strong" ? sug[0] : code);
      if (cur && !names.includes(cur)) sel.insertBefore(h("option", { value: cur }, cur), sel.lastChild);
      sel.value = cur;
      sel.onchange = () => { if (sel.value === "__new") { const n = prompt(t("new_speaker_q")); if (n && n.trim()) { sel.insertBefore(h("option", { value: n.trim() }, n.trim()), sel.lastChild); sel.value = n.trim(); } else sel.value = ""; } };
      const rem = h("input", { type: "checkbox", checked: libOn && !!v.print, disabled: !(libOn && v.print) });
      rows[label] = { sel, rem };
      const hint = sug && !v.confirmed ? h("div", { class: "small", style: { color: "var(--star)" } }, t(sug[2] === "strong" ? "sounds_like" : "might_be", { name: sug[0], pct: Math.round(sug[1] * 100) })) : null;
      add(list, h("div", { class: "voice-row" },
        h("div", {}, h("div", { class: "row", style: { gap: "8px" } }, h("span", { class: "swatch", style: `--c:${colourOf(label)}` }), h("b", {}, label),
          h("span", { class: "small faint" }, fmtTs(v.seconds).slice(3))), hint),
        h("button", { class: "btn sm", onclick: () => seek((v.sample || [0])[0], true) }, icon("play"), t("listen")),
        h("div", { style: { gridColumn: "1 / -1" } }, sel),
        libOn && v.print ? h("label", { class: "small muted row", style: { gridColumn: "1 / -1", gap: "8px" } }, rem, t("remember")) : null));
    }
    add(box, h("h2", {}, t("who")), h("p", { class: "muted small" }, t("anon_explain")), list,
      h("div", { class: "row", style: { justifyContent: "flex-end", marginTop: "14px" } },
        h("button", { class: "btn ghost", onclick: close }, t("cancel")),
        h("button", { class: "btn green", onclick: async () => { close(); await saveVoices(rows, voices); } }, t("save"))));
  });
}

async function saveVoices(rows, voices) {
  let lib = null, libFile = null;
  if (S.project.settings?.voice_library) {
    libFile = S.files.find((f) => f.name === VOICES);
    try { lib = libFile ? JSON.parse(await S.backend.readText(libFile.id)) : null; } catch {}
    lib = lib || { app: "Rangnge", kind: "voice library", people: {} };
  }
  for (const [label, { sel, rem }] of Object.entries(rows)) {
    const name = sel.value;
    if (!name) continue;
    const from = voices[label].confirmed || label;
    if (from !== name) TX.renameSpeaker(S.doc, from, name);
    voices[label].confirmed = name;
    delete voices[label].auto;
    addProfile(name);
    if (/^P\d+$/.test(name)) { const p = S.project.speakers.find((x) => x.name === name); if (p) p.code = name; }
    if (lib && rem.checked && voices[label].print) {
      const p = lib.people[name] || (lib.people[name] = { prints: [], sources: [] });
      p.prints = [...p.prints, voices[label].print].slice(-6);
      p.sources = [...(p.sources || []), S.cur.audio.name].slice(-6);
    }
  }
  try {
    S.side.result.voices = voices;
    S.side.history = [...(S.side.history || []), event("voices named")];
    await S.backend.updateText(S.sideFile.id, JSON.stringify(S.side, null, 1), "application/json");
    await saveTranscript();
    await saveProject();
    if (lib) {
      lib.updated = new Date().toISOString();
      if (libFile) await S.backend.updateText(libFile.id, JSON.stringify(lib), "application/json");
      else S.files.push(await S.backend.createText(S.folder.id, VOICES, JSON.stringify(lib), "application/json"));
    }
    renderDetail();
  } catch (e) { toast(t("err_generic", { msg: e.message })); }
}

// ------------------------------------------------------------------ details: properties + timeline
function openDetails() {
  const r = S.cur, od = r.side?.order || {}, meta = r.side?.result?.meta || {};
  const size = +r.audio.size || od.audio?.size || 0;
  const mb = size ? (size / 1048576).toFixed(1) + " MB" : "—";
  const dur = meta.duration || r.audio.duration;
  const voices = Object.entries(r.side?.result?.voices || {});
  const hist = [...(r.side?.history || [])].sort((a, b) => (a.at || "").localeCompare(b.at || ""));
  const fmt = (iso) => { try { return new Date(iso).toLocaleString(getLang() === "id" ? "id-ID" : "en-GB", { day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" }); } catch { return iso || ""; } };
  sheet((box, close) => add(box,
    h("span", { class: "eyebrow" }, t("details")), h("h2", { style: { margin: "4px 0 10px" } }, r.stem),
    od.description ? h("p", { class: "quip" }, "“" + od.description + "”") : null,
    h("dl", { class: "kv" },
      h("dt", {}, t("recorded_on")), h("dd", {}, od.recorded || "—"),
      h("dt", {}, t("ordered_by")), h("dd", {}, od.by ? `${od.by.name || ""} ${od.by.email ? "· " + od.by.email : ""}` : "—"),
      h("dt", {}, t("file")), h("dd", {}, r.audio.name),
      h("dt", {}, t("size")), h("dd", {}, mb),
      h("dt", {}, t("length")), h("dd", {}, dur ? fmtTs(dur) : "—"),
      h("dt", {}, t("status")), h("dd", {}, t("st_" + (stateOf(r) === "new" ? "new" : stateOf(r)))),
      h("dt", {}, t("speakers")), h("dd", {}, voices.length ? voices.map(([l, v]) => v.confirmed || l).join(", ") : "—")),
    h("h3", { style: { margin: "18px 0 6px" } }, t("timeline")),
    hist.length ? h("ol", { class: "timeline" }, ...hist.map((x) => h("li", {}, h("span", { class: "tiny faint mono" }, fmt(x.at)), h("div", {}, x.what), h("div", { class: "tiny faint" }, x.by || ""))))
      : h("p", { class: "small muted" }, t("no_history")),
    h("div", { class: "row", style: { justifyContent: "flex-end", marginTop: "14px" } }, h("button", { class: "btn", onclick: close }, t("close")))));
}

// ------------------------------------------------------------------ export
function exportMenu(e) {
  const stem = S.cur.stem;
  menu(e.clientX, e.clientY, [
    { label: t("ex_md"), run: () => download(stem + ".transcript.md", TX.serialize(S.doc), "text/markdown") },
    { label: t("ex_txt"), run: () => download(stem + ".txt", TX.toText(S.doc)) },
    { label: t("ex_pseudo"), run: () => { const r = TX.toPseudonymous(S.doc, profiles()); download(stem + " (anonymous).txt", r.text); download(stem + " (KEY - keep separately).csv", "code,name\n" + r.key, "text/csv"); } },
    { label: t("ex_srt"), run: () => download(stem + ".srt", TX.toSrt(S.doc, S.side?.result?.meta?.duration)) },
  ]);
}

// ------------------------------------------------------------------ speakers & glossary sheets
function openSpeakers() {
  sheet((box, close) => {
    const tb = h("tbody");
    const draw = () => put(tb, ...profiles().map((p, i) => {
      const upd = (k) => (e) => { S.project.speakers[i] = { ...profiles()[i], [k]: e.target.value }; };
      return h("tr", {},
        h("td", {}, h("input", { type: "color", value: p.colour, oninput: upd("colour"), "aria-label": t("colour") })),
        h("td", {}, h("input", { type: "text", value: p.name, oninput: upd("name"), "aria-label": t("name") })),
        h("td", {}, h("input", { type: "text", value: p.role || "", placeholder: t("role"), oninput: upd("role") })),
        h("td", { style: { width: "84px" } }, h("input", { type: "text", value: p.code || "", placeholder: "P01", oninput: upd("code") })),
        h("td", {}, h("button", { class: "btn ghost icon sm", "aria-label": "remove", onclick: () => { S.project.speakers.splice(i, 1); draw(); } }, icon("x"))));
    }));
    draw();
    const lib = h("input", { type: "checkbox", checked: !!S.project.settings?.voice_library,
      onchange: async (e) => {
        if (e.target.checked && !(await confirmSheet(t("vl_title"), t("vl_body"), t("vl_on"), t("cancel")))) { e.target.checked = false; return; }
        S.project.settings = { ...S.project.settings, voice_library: e.target.checked };
      } });
    add(box, h("h2", {}, t("sp_title")), h("p", { class: "muted small" }, t("sp_sub")),
      h("table", { class: "spk-table" }, tb),
      h("button", { class: "btn sm", style: { marginTop: "8px" }, onclick: () => { addProfile(`Person ${profiles().length + 1}`); draw(); } }, "＋ " + t("sp_add")),
      h("div", { class: "card tight", style: { marginTop: "16px" } }, h("h3", {}, t("vl_title")), h("p", { class: "small muted" }, t("vl_body")),
        h("label", { class: "row small", style: { gap: "8px" } }, lib, t("vl_on"))),
      h("div", { class: "row", style: { justifyContent: "flex-end", marginTop: "16px" } },
        h("button", { class: "btn green", onclick: async () => { close(); await saveProject(); if (S.doc) renderDetail(); } }, t("save"))));
  });
}

function openGlossary() {
  sheet((box, close) => {
    const rows = (S.project.glossary || []).map((r) => [...r]);
    const tb = h("tbody");
    const draw = () => put(tb, ...rows.map((r, i) => h("tr", {},
      h("td", {}, h("input", { type: "text", value: r[0], placeholder: t("heard"), oninput: (e) => { rows[i][0] = e.target.value; } })),
      h("td", {}, h("input", { type: "text", value: r[1], placeholder: t("correct"), oninput: (e) => { rows[i][1] = e.target.value; } })),
      h("td", {}, h("button", { class: "btn ghost icon sm", onclick: () => { rows.splice(i, 1); draw(); } }, icon("x"))))));
    draw();
    add(box, h("h2", {}, t("glossary")), h("p", { class: "muted small" }, t("gl_sub")), h("table", { class: "spk-table" }, tb),
      h("button", { class: "btn sm", style: { marginTop: "8px" }, onclick: () => { rows.push(["", ""]); draw(); } }, "＋"),
      h("div", { class: "row", style: { justifyContent: "flex-end", marginTop: "16px" } },
        h("button", { class: "btn", onclick: async () => { S.project.glossary = rows.filter((r) => r[0]); await saveProject(); const n = TX.applyGlossary(S.doc, S.project.glossary); close(); if (n) { scheduleSave(0); renderDetail(); } toast(`${n} ✓`); } }, t("gl_apply")),
        h("button", { class: "btn green", onclick: async () => { S.project.glossary = rows.filter((r) => r[0]); close(); await saveProject(); } }, t("save"))));
  });
}

// ------------------------------------------------------------------ settings
function openSettings() {
  sheet((box, close) => {
    const key = h("input", { type: "password", placeholder: OWN.getKey() ? "••••••••  (saved)" : "sk-…", autocomplete: "off" });
    const eng = CFG.engines.length ? CFG.engines : [{ name: "—", email: "" }];
    add(box, 
      h("h2", {}, t("settings")),
      h("div", { class: "stack", style: { marginTop: "14px" } },
        h("div", { class: "spread" }, h("span", { class: "eyebrow" }, t("theme")),
          h("div", { class: "seg" }, ...["day", "night"].map((th) => h("button", { "aria-pressed": String(document.documentElement.dataset.theme === th), onclick: () => { applyTheme(th); close(); openSettings(); renderTop(); } }, t(th))))),
        h("div", { class: "spread" }, h("span", { class: "eyebrow" }, t("language")),
          h("div", { class: "seg" }, ...["en", "id"].map((l) => h("button", { "aria-pressed": String(getLang() === l), onclick: () => { setLang(l); close(); S.folder ? renderProject() : boot(); openSettings(); } }, l === "en" ? "English" : "Indonesia")))),
        S.folder ? h("div", { class: "card tight stack" },
          h("div", { class: "eyebrow" }, t("folder")), h("div", {}, h("b", {}, S.folder.name)),
          S.folder.driveId ? h("div", { class: "small muted" }, t("in_shared_drive")) : null,
          h("div", { class: "row" },
            S.backend.kind !== "demo" ? h("button", { class: "btn sm", onclick: () => { close(); chooseFolder(); } }, t("change_folder")) : null,
            S.folder.webViewLink ? h("a", { class: "btn sm ghost", href: S.folder.webViewLink, target: "_blank", rel: "noopener" }, "Drive ↗") : null),
          S.backend.kind !== "demo" ? h("button", { class: "btn ghost sm", title: t("connect_existing_sub"), onclick: async () => {
            const got = await S.backend.picker({ mimeTypes: "application/json", multi: true, title: t("connect_existing") });
            if (got.length) { close(); loadProject(); } } }, t("connect_existing")) : null) : null,
        h("div", { class: "card tight stack" },
          h("h3", {}, t("own_key_title")), h("p", { class: "small muted" }, t("own_key_body")), h("p", { class: "small faint" }, t("own_key_warn")),
          h("div", { class: "row" }, h("div", { class: "grow" }, key),
            h("button", { class: "btn sm green", onclick: () => { OWN.setKey(key.value.trim()); key.value = ""; toast(t("key_saved")); } }, t("save")),
            OWN.getKey() ? h("button", { class: "btn sm ghost", onclick: () => { OWN.setKey(""); toast(t("key_removed")); close(); openSettings(); } }, "✕") : null)),
        h("div", { class: "card tight" }, h("span", { class: "eyebrow" }, t("engine_people")),
          h("dl", { class: "kv", style: { marginTop: "8px" } }, ...eng.flatMap((e) => [h("dt", {}, e.name), h("dd", {}, e.email)]))),
        h("div", { class: "card tight" }, h("h3", {}, t("data_title")), h("p", { class: "small muted" }, t("data_body"))),
        h("div", { class: "spread" }, h("span", { class: "small faint" }, S.user?.email || ""),
          h("button", { class: "btn", onclick: () => { close(); S.backend.signOut(); Object.assign(S, { user: null, folder: null, cur: null, doc: null }); stopAudio(); toast(t("signed_out")); boot(); } }, t("signout")))));
  });
}

// ------------------------------------------------------------------ start
if ("serviceWorker" in navigator && location.protocol === "https:") navigator.serviceWorker.register("sw.js").catch(() => {});
if (new URLSearchParams(location.search).has("demo")) signIn(new DemoBackend()); else boot();
