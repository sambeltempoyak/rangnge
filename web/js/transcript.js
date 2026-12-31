// The transcript file format, identical to Rangnge desktop:
//   ---  front matter  ---
//   # title
//   [HH:MM:SS] **Speaker:** text
// Everything in here is plain data in, plain data out (no page, no network), so it is tested on
// its own in tests/web and against the same cases as desktop/app/exports.py.
import { fmtTs } from "./ui.js";

const TS = /^\s*\[(\d{1,2}):(\d{2}):(\d{2})\]\s?/;
const SPK = /^\*\*([^*\n]{1,60}?):\*\*\s?/;

export function parse(md) {
  const lines = (md || "").replace(/^\uFEFF/, "").replace(/\r/g, "").split("\n");
  const doc = { front: [], title: "", lines: [], extra: [] };
  let i = 0;
  if (lines[0]?.trim() === "---") {
    const end = lines.findIndex((l, k) => k > 0 && l.trim() === "---");
    if (end > 0) { doc.front = lines.slice(1, end); i = end + 1; }      // an unclosed block is not front matter
  }
  for (; i < lines.length; i++) {
    const l = lines[i];
    if (!doc.title && !doc.lines.length && l.startsWith("# ")) { doc.title = l.slice(2).trim(); continue; }
    const m = l.match(TS);
    if (m) {
      const t = (+m[1]) * 3600 + (+m[2]) * 60 + (+m[3]);
      let rest = l.slice(m[0].length), spk = null;
      const sm = rest.match(SPK);
      if (sm) { spk = sm[1]; rest = rest.slice(sm[0].length); }
      doc.lines.push({ t, spk, text: rest });
    } else if (l.trim() && doc.lines.length) {
      doc.lines[doc.lines.length - 1].text += "\n" + l;     // a hand-made continuation line
    } else if (l.trim()) doc.extra.push(l);
  }
  return doc;
}

export function frontValue(doc, key) {
  const row = doc.front.find((r) => r.startsWith(key + ":"));
  return row ? row.slice(key.length + 1).trim().replace(/^"|"$/g, "") : "";
}

// speaker names travel inside **…:** so they cannot hold asterisks, colons at the end or line breaks
export const cleanName = (s) => (s || "").replace(/[*\r\n]+/g, " ").replace(/\s+/g, " ").replace(/[:\s]+$/, "").trim().slice(0, 60);

export function serialize(doc) {
  const out = [];
  if (doc.front.length) out.push("---", ...doc.front, "---", "");
  if (doc.title) out.push("# " + doc.title, "");
  out.push(...doc.extra);
  if (doc.extra.length) out.push("");
  for (const l of doc.lines) {
    const text = l.text.trim().replace(/\n{2,}/g, "\n").replace(/\n(?=\s*\[\d{1,2}:\d{2}:\d{2}\])/g, " ");
    out.push(`[${fmtTs(l.t)}] ` + (l.spk ? `**${l.spk}:** ` : "") + text);
  }
  return out.join("\n") + "\n";
}

export function fromSegments(name, segments, meta) {
  const now = new Date();
  const p = (n) => String(n).padStart(2, "0");
  const stamp = `${now.getFullYear()}-${p(now.getMonth() + 1)}-${p(now.getDate())} ${p(now.getHours())}:${p(now.getMinutes())}`;
  return {
    front: [`source: "${name}"`, `transcribed: ${stamp}`, `model: ${meta.model || ""}`, `engine: ${meta.engine || ""}`,
      `language: ${meta.language || ""}`, `duration: ${fmtTs(meta.duration || 0)}`, "speakers: ", "status: draft", "tags: [transcript]"],
    title: name.replace(/\.[^.]+$/, ""), extra: [],
    lines: segments.filter((s) => s.text.trim()).map((s) => ({ t: Math.floor(s.start), spk: null, text: s.text.trim() })),
  };
}

export function placeholder(name, by) {
  return `---\nsource: "${name}"\nstatus: queued\nrequested_by: ${by || ""}\n---\n\nWaiting for an engine to transcribe this recording.\n`;
}
export const isPlaceholder = (doc) => !doc.lines.length && /^(queued|working|downloaded)$/.test(frontValue(doc, "status"));

const esc = (s) => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
const isUpper = (c) => !!c && c !== c.toLowerCase();
const isLower = (c) => !!c && c !== c.toUpperCase();
const keepCase = (found, rep) => (isUpper(found[0]) && isLower(rep[0]) ? rep[0].toUpperCase() + rep.slice(1) : rep);

// ---------------------------------------------------------------- glossary
function patterns(rows) {
  return rows.filter(([a, b]) => a && a !== b).sort((x, y) => y[0].length - x[0].length).map(([a, b = ""]) => {
    let before = "(?<![\\p{L}\\p{N}_])", after = "(?![\\p{L}\\p{N}_])";
    const i = b.toLowerCase().indexOf(a.toLowerCase());
    if (i >= 0) {                               // "uma" -> "uma (rumah)": leave the places already corrected
      if (i > 0) before += `(?<!${esc(b.slice(0, i))})`;
      if (b.slice(i + a.length)) after += `(?!${esc(b.slice(i + a.length))})`;
    }
    return [new RegExp(before + esc(a) + after, "giu"), b];
  });
}
function glossaryText(text, pats) {
  let n = 0;
  for (const [re, rep] of pats) text = text.replace(re, (m) => { const r = keepCase(m, rep); if (r !== m) n++; return r; });
  return [text, n];
}
export function applyGlossary(doc, rows) {
  const pats = patterns(rows);
  let n = 0;
  for (const l of doc.lines) { const [x, k] = glossaryText(l.text, pats); l.text = x; n += k; }
  return n;
}

// ---------------------------------------------------------------- speakers
export function renameSpeakers(doc, map) {          // all at once, so two names can be swapped safely
  let n = 0;
  for (const l of doc.lines) if (l.spk && Object.hasOwn(map, l.spk) && map[l.spk] !== l.spk) { l.spk = map[l.spk]; n++; }
  return n;
}

// ---------------------------------------------------------------- lines and the machine's word times
const windowEnd = (lines, i) => { const t = lines[i].t; for (let k = i + 1; k < lines.length; k++) if (lines[k].t > t) return lines[k].t; return Infinity; };
export function lineWords(lines, i, segments) {      // [[start, end, word, probability], …] spoken during line i
  const a = Math.floor(lines[i].t), b = windowEnd(lines, i), out = [];
  for (const s of segments || []) {
    if (s.end < a || s.start >= b) continue;
    for (const w of s.words || []) if (w[0] >= a && w[0] < b) out.push(w);
  }
  return out;
}
export function doubtLines(lines, segments) {        // numbers of the lines worth a second listen
  const out = new Set();
  if (!segments?.length) return out;
  lines.forEach((l, i) => {
    if (i && lines[i - 1].t === l.t) { if (out.has(i - 1)) out.add(i); return; }
    const w = lineWords(lines, i, segments).map((x) => x[3]).filter((x) => x != null);
    if (w.length && w.reduce((p, c) => p + c, 0) / w.length < 0.55) { out.add(i); return; }
    const a = Math.floor(l.t), b = windowEnd(lines, i);
    if (segments.some((s) => s.start >= a && s.start < b && ((s.avg_logprob ?? 0) < -1 || (s.no_speech_prob ?? 0) > 0.6))) out.add(i);
  });
  return out;
}

const tokens = (s) => s.trim().split(/\s+/).filter(Boolean);
export function splitLine(doc, i, at, segments, now = null) {
  const l = doc.lines[i], left = l.text.slice(0, at).trimEnd(), right = l.text.slice(at).trim();
  if (!left.trim() || !right) return false;
  const end = windowEnd(doc.lines, i);
  const total = tokens(l.text).length, before = tokens(left).length, words = lineWords(doc.lines, i, segments);
  let t;
  if (now != null && now > l.t && now < end) t = now;                                   // you are listening right there
  else if (words.length) t = words[Math.min(words.length - 1, Math.round(before * words.length / total))][0];
  else t = l.t + (isFinite(end) ? end - l.t : Math.max(2, l.text.length / 14)) * left.length / l.text.length;
  doc.lines.splice(i, 1, { ...l, text: left }, { t: Math.max(l.t, Math.floor(t)), spk: l.spk, text: right });
  return true;
}
export function mergeUp(doc, i) {
  if (i < 1) return -1;
  const a = doc.lines[i - 1], b = doc.lines[i], at = a.text.trimEnd().length;
  a.text = [a.text.trim(), b.text.trim()].filter(Boolean).join(" ");
  a.spk = a.spk || b.spk;
  doc.lines.splice(i, 1);
  return at;                                          // where the caret belongs in the joined line
}

export function replaceAll(doc, find, rep, { word = false, matchCase = false, dry = false } = {}) {
  if (!find) return 0;
  const re = new RegExp(word ? `(?<![\\p{L}\\p{N}_])${esc(find)}(?![\\p{L}\\p{N}_])` : esc(find), matchCase ? "gu" : "giu");
  let n = 0;
  for (const l of doc.lines) {
    const x = l.text.replace(re, (m) => { n++; return matchCase ? rep : keepCase(m, rep); });
    if (!dry) l.text = x;
  }
  return n;
}

// ---------------------------------------------------------------- learning from corrections
// Compare what the machine wrote with what the person left standing; a change made more than once
// is worth a glossary entry. Only suggestions: nothing is corrected by itself.
const bare = (w) => w.replace(/^[^\p{L}\p{N}]+|[^\p{L}\p{N}]+$/gu, "");
function changes(a, b) {                               // word-level diff -> replaced stretches of 1–3 words
  const A = a.map((w) => bare(w).toLowerCase()), B = b.map((w) => bare(w).toLowerCase());
  const m = A.length, n = B.length, L = Array.from({ length: m + 1 }, () => new Uint16Array(n + 1));
  for (let i = m - 1; i >= 0; i--) for (let j = n - 1; j >= 0; j--) L[i][j] = A[i] === B[j] ? L[i + 1][j + 1] + 1 : Math.max(L[i + 1][j], L[i][j + 1]);
  const out = [];
  let i = 0, j = 0;
  while (i < m || j < n) {
    if (i < m && j < n && A[i] === B[j]) { i++; j++; continue; }
    const i0 = i, j0 = j;
    while ((i < m || j < n) && !(i < m && j < n && A[i] === B[j])) {
      if (j >= n || (i < m && L[i + 1][j] >= L[i][j + 1])) i++; else j++;
    }
    const x = a.slice(i0, i).map(bare).filter(Boolean), y = b.slice(j0, j).map(bare).filter(Boolean);
    if (x.length && y.length && x.length <= 3 && y.length <= 3) out.push([x.join(" "), y.join(" ")]);
  }
  return out;
}
export function learned(doc, segments, glossary = [], min = 2) {
  const pats = patterns(glossary), known = new Set(glossary.map((r) => (r[0] || "").toLowerCase())), seen = new Map();
  doc.lines.forEach((l, i) => {
    if (i && doc.lines[i - 1].t === l.t) return;       // two lines in one second: too close to tell apart
    const words = lineWords(doc.lines, i, segments).map((w) => w[2]);
    if (!words.length || words.length > 400) return;
    const [machine] = glossaryText(words.join("").trim() || "", pats);
    let mine = l.text;
    for (let k = i + 1; k < doc.lines.length && doc.lines[k].t === l.t; k++) mine += " " + doc.lines[k].text;
    for (const [x, y] of changes(tokens(machine), tokens(mine))) {
      if (x.length < 3 || known.has(x.toLowerCase()) || x.toLowerCase() === y.toLowerCase()) continue;
      const key = x.toLowerCase() + "\u0000" + y.toLowerCase();
      const e = seen.get(key) || { heard: x.toLowerCase(), correct: y, n: 0 };
      e.n++;
      if (isLower(y[0])) e.correct = y;                // prefer the spelling from the middle of a sentence
      seen.set(key, e);
    }
  });
  return [...seen.values()].filter((e) => e.n >= min).sort((a, b) => b.n - a.n).slice(0, 12);
}

// ---------------------------------------------------------------- exports
export function paragraphs(doc, nameOf = (s) => s) {
  const out = [];
  for (const l of doc.lines) {
    const text = l.text.trim().replace(/\s*\n\s*/g, " ");
    if (!text) continue;
    const who = l.spk ? nameOf(l.spk) : "", last = out[out.length - 1];
    if (last && last.who === who) last.text += " " + text;
    else out.push({ who, t: l.t, text });
  }
  return out;
}
export function toText(doc) {
  return (doc.title ? doc.title + "\n\n" : "") + paragraphs(doc).map((p) => (p.who ? p.who + ": " : "") + p.text).join("\n\n") + "\n";
}

// Ways of addressing someone: on their own they do not say who it is, so they may stay in the text.
const TITLES = new Set(("ibu bu bapak pak bpk mama mam papa bapa ama ina kak kakak adik adek ade mas mbak bang abang om tante nenek kakek opa oma " +
  "tuan nyonya nona haji hajah pendeta romo pastor suster bruder guru kepala desa dokter dr prof mr mrs ms miss sir the van der den de dan and").split(" "));
export const isAnonymousLabel = (s) => /^(speaker|person|pembicara|orang) \d+$/i.test(s) || /^[A-Z]{1,3}\d{1,3}$/.test(s);

/** Codes instead of names. `profiles` = everyone known in the folder (they may be talked about without speaking);
 *  `hide` = extra words the person ticked. Returns the text, the key, and words that still look like names. */
export function toPseudonymous(doc, profiles = [], hide = [], hiddenWord = "[…]") {
  const codes = new Map(), taken = new Set(profiles.map((p) => (p.code || "").trim()).filter(Boolean));
  const speaking = [...new Set(doc.lines.map((l) => l.spk).filter(Boolean))];
  for (const s of speaking) if (/^[A-Z]{1,3}\d{1,3}$/.test(s)) taken.add(s);
  let k = 1;
  const next = () => { let c; do c = "P" + String(k++).padStart(2, "0"); while (taken.has(c)); taken.add(c); return c; };
  const used = new Map();                                // one code never stands for two people
  for (const name of [...speaking, ...profiles.map((p) => p.name).filter((n) => n && !speaking.includes(n))]) {
    let c = (profiles.find((p) => p.name === name)?.code || "").trim();
    if (!c && /^[A-Z]{1,3}\d{1,3}$/.test(name)) c = name;
    if (!c || (used.has(c) && used.get(c) !== name)) c = next();
    used.set(c, name); codes.set(name, c);
  }
  const L = "(?<![\\p{L}\\p{N}])", R = "(?![\\p{L}\\p{N}])";
  const rules = [], parts = new Map();
  for (const [name, code] of codes) {
    if (isAnonymousLabel(name)) continue;
    const ws = name.split(/\s+/).filter(Boolean);
    rules.push([new RegExp(L + ws.map(esc).join("\\s+") + R, "giu"), code, name.length + 1000]);
    for (const w of ws) if (w.length > 2 && !TITLES.has(w.toLowerCase()) && /^\p{Lu}/u.test(w)) parts.set(w, parts.has(w) && parts.get(w) !== code ? hiddenWord : code);
  }
  for (const w of hide) if (w.trim()) rules.push([new RegExp(L + esc(w.trim()) + R, "giu"), hiddenWord, w.length + 500]);
  // a name on its own ("Rambu" for Ibu Rambu), only when written as a name, so ordinary words stay
  for (const [w, code] of parts) rules.push([new RegExp(`${L}(?:${esc(w)}|${esc(w.toUpperCase())})${R}`, "gu"), code, w.length]);
  rules.sort((a, b) => b[2] - a[2]);
  // codes go in as private marks first, so one replacement can never be caught by the next
  const marks = [];
  const scrub = (txt) => rules.reduce((s, [re, code]) => s.replace(re, () => { marks.push(code); return `\uE000${marks.length - 1}\uE001`; }), txt)
    .replace(/\uE000(\d+)\uE001/g, (_, i) => marks[+i]);
  const paras = paragraphs(doc, (s) => codes.get(s)).map((p) => ({ ...p, text: scrub(p.text) }));
  const body = paras.map((p) => (p.who ? p.who + ": " : "") + p.text).join("\n\n");
  const q = (s) => (/[",\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s);
  const mentioned = [...codes].filter(([n, c]) => speaking.includes(n) || body.includes(c));
  return { text: body + "\n", paras, codes: Object.fromEntries(codes), title: scrub(doc.title || ""),
    key: "code,name\n" + mentioned.map(([n, c]) => `${q(c)},${q(n)}`).join("\n") + "\n",
    check: nameLike(paras.map((p) => p.text), new Set([...codes.values()])) };
}
// Words written with a capital in the middle of a sentence: people, villages, clans. For the person to judge.
function nameLike(texts, codes) {
  const n = new Map();
  for (const txt of texts) for (const m of txt.matchAll(/(?<=[\p{L}\p{N},;)] )\p{Lu}[\p{L}'’-]+(?: \p{Lu}[\p{L}'’-]+)*/gu)) {
    const ws = m[0].split(" ").filter((w) => !codes.has(w));
    while (ws.length && TITLES.has(ws[0].toLowerCase())) ws.shift();
    const w = ws.join(" ");
    if (w.length > 2 && !TITLES.has(w.toLowerCase())) n.set(w, (n.get(w) || 0) + 1);
  }
  return [...n].sort((a, b) => b[1] - a[1]).map(([w, c]) => ({ word: w, n: c })).slice(0, 60);
}
/** A file name that does not give the person away. */
export function safeStem(stem, codes) {
  const low = stem.toLowerCase();
  const leaks = Object.keys(codes).some((n) => !isAnonymousLabel(n) && n.toLowerCase().split(/\s+/).some((w) => w.length > 2 && !TITLES.has(w) && low.includes(w)));
  return leaks ? "transcript" : stem;
}

// Lines written in the same second share that stretch of words between them, by length.
function shares(lines, segments) {
  const out = [];
  for (let i = 0, k; i < lines.length; i = k) {
    for (k = i + 1; k < lines.length && lines[k].t === lines[i].t; k++);
    const words = lineWords(lines, i, segments), size = lines.slice(i, k).map((l) => tokens(l.text).length), all = size.reduce((a, b) => a + b, 0) || 1;
    let seen = 0;
    for (const n of size) { out.push(words.slice(Math.floor(seen * words.length / all), Math.floor((seen + n) * words.length / all))); seen += n; }
  }
  return out;
}
export function toSrt(doc, duration, segments) {
  const ts = (s) => { const ms = Math.round(s * 1000); return fmtTs(ms / 1000) + "," + String(ms % 1000).padStart(3, "0"); };
  const L = doc.lines, said = shares(L, segments);
  const start = L.map((l, i) => (said[i].length && said[i][0][0] - l.t < (i && L[i - 1].t === l.t ? Infinity : 1.5) ? said[i][0][0] : l.t));
  for (let i = 1; i < start.length; i++) if (start[i] <= start[i - 1]) start[i] = start[i - 1] + 0.4;   // same second: one after the other
  return L.map((l, i) => {
    const heard = said[i].length ? said[i][said[i].length - 1][1] : start[i] + Math.max(1.5, l.text.length / 13);
    let end = Math.min(heard + 0.2, start[i] + 12, i + 1 < start.length ? start[i + 1] : duration || Infinity);
    if (end <= start[i]) end = i + 1 < start.length ? start[i + 1] : start[i] + 1.5;
    return `${i + 1}\n${ts(start[i])} --> ${ts(end)}\n${l.spk ? l.spk + ": " : ""}${l.text.trim().replace(/\n+/g, " ")}\n`;
  }).join("\n");
}
export function quote(doc, line, recordingName) {
  return `“${line.text.trim()}” (${line.spk || "unknown speaker"}, ${recordingName}, ${fmtTs(line.t)})`;
}
