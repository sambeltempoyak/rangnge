// The transcript file format, identical to Rangnge desktop:
//   ---  front matter  ---
//   # title
//   [HH:MM:SS] **Speaker:** text
import { fmtTs } from "./ui.js";

const TS = /^\s*\[(\d{1,2}):(\d{2}):(\d{2})\]\s?/;
const SPK = /^\*\*([^*\n]{1,60}?):\*\*\s?/;

export function parse(md) {
  const lines = (md || "").replace(/\r/g, "").split("\n");
  const doc = { front: [], title: "", lines: [], extra: [] };
  let i = 0;
  if (lines[0]?.trim() === "---") {
    i = 1;
    while (i < lines.length && lines[i].trim() !== "---") doc.front.push(lines[i++]);
    i++;
  }
  for (; i < lines.length; i++) {
    const l = lines[i];
    if (!doc.title && l.startsWith("# ")) { doc.title = l.slice(2).trim(); continue; }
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

export function serialize(doc) {
  const out = [];
  if (doc.front.length) out.push("---", ...doc.front, "---", "");
  if (doc.title) out.push("# " + doc.title, "");
  out.push(...doc.extra);
  for (const l of doc.lines) out.push(`[${fmtTs(l.t)}] ` + (l.spk ? `**${l.spk}:** ` : "") + l.text.trim());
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
    lines: segments.filter((s) => s.text.trim()).map((s) => ({ t: s.start, spk: null, text: s.text.trim() })),
  };
}

export function placeholder(name, by) {
  return `---\nsource: "${name}"\nstatus: queued\nrequested_by: ${by || ""}\n---\n\nWaiting for an engine to transcribe this recording.\n`;
}

const esc = (s) => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
export function applyGlossary(doc, rows) {
  let n = 0;
  const pats = rows.filter(([a, b]) => a && a !== b).sort((x, y) => y[0].length - x[0].length)
    .map(([a, b]) => [new RegExp(`(?<![\\p{L}\\p{N}_])${esc(a)}(?![\\p{L}\\p{N}_])`, "giu"), b, a]);
  for (const l of doc.lines) {
    for (const [re, rep, heard] of pats) {
      if (rep.toLowerCase().includes(heard.toLowerCase()) && l.text.includes(rep)) continue;   // already corrected
      l.text = l.text.replace(re, (m) => { n++; return m[0] === m[0].toUpperCase() && rep[0] === rep[0].toLowerCase() ? rep[0].toUpperCase() + rep.slice(1) : rep; });
    }
  }
  return n;
}

export function renameSpeaker(doc, from, to) {
  let n = 0;
  for (const l of doc.lines) if (l.spk === from) { l.spk = to; n++; }
  return n;
}

// -------- exports
function paragraphs(doc, nameOf = (s) => s) {
  const out = [];
  for (const l of doc.lines) {
    const who = l.spk ? nameOf(l.spk) : "";
    const last = out[out.length - 1];
    if (last && last.who === who) last.text += " " + l.text.trim();
    else out.push({ who, t: l.t, text: l.text.trim() });
  }
  return out;
}
export function toText(doc) {
  return (doc.title ? doc.title + "\n\n" : "") + paragraphs(doc).map((p) => (p.who ? p.who + ": " : "") + p.text).join("\n\n") + "\n";
}
export function toPseudonymous(doc, profiles) {
  const codes = {};
  let k = 1;
  for (const l of doc.lines) if (l.spk && !codes[l.spk]) {
    const prof = profiles.find((p) => p.name === l.spk);
    codes[l.spk] = (prof && prof.code) || `P${String(k).padStart(2, "0")}`;
    k++;
  }
  const names = Object.keys(codes).sort((a, b) => b.length - a.length);
  const hide = (txt) => names.reduce((s, n) => s.replace(new RegExp(`(?<![\\p{L}])${esc(n)}(?![\\p{L}])`, "gu"), codes[n]), txt);
  const body = paragraphs(doc, (s) => codes[s]).map((p) => (p.who ? p.who + ": " : "") + hide(p.text)).join("\n\n");
  return { text: body + "\n", key: Object.entries(codes).map(([n, c]) => `${c},${n}`).join("\n") + "\n" };
}
export function toSrt(doc, duration) {
  const ts = (s) => fmtTs(s) + "," + String(Math.round((s % 1) * 1000)).padStart(3, "0");
  return doc.lines.map((l, i) => {
    const end = doc.lines[i + 1] ? doc.lines[i + 1].t : Math.max(l.t + 4, duration || l.t + 4);
    return `${i + 1}\n${ts(l.t)} --> ${ts(Math.min(end, l.t + 8))}\n${l.spk ? l.spk + ": " : ""}${l.text.trim()}\n`;
  }).join("\n");
}
export function quote(doc, line, recordingName) {
  return `“${line.text.trim()}” (${line.spk || "unknown speaker"}, ${recordingName}, ${fmtTs(line.t)})`;
}
