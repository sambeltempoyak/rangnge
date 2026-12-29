// "Bring your own key": the person's own OpenAI account does the listening, straight from this
// browser. Rangnge has no server; the key stays in this browser only (localStorage, this device).
const KEY = "rangnge.ownkey.openai";
export const getKey = () => { try { return localStorage.getItem(KEY) || ""; } catch { return ""; } };
export const setKey = (k) => { try { k ? localStorage.setItem(KEY, k) : localStorage.removeItem(KEY); } catch {} };

const LIMIT = 24 * 1024 * 1024;   // OpenAI accepts up to 25 MB per request
const PIECE = 600;                // seconds per piece when a big file must be cut
const KNOWN = new Set(["id", "ms", "en"]);   // the service refuses languages off its list (Javanese, Sundanese): let it guess those

/** A quiet moment near `at` (up to 20 s before it), so a word is not cut in two. */
export function quietCut(mono, at, rate) {
  if (at >= mono.length) return mono.length;
  const win = Math.round(rate * 0.2), from = Math.max(0, at - rate * 20);
  let best = at, low = Infinity;
  for (let s = from; s + win <= at; s += win) {
    let e = 0;
    for (let i = s; i < s + win; i += 4) e += mono[i] * mono[i];
    if (e < low) { low = e; best = s + (win >> 1); }
  }
  return best;
}

async function send(blob, filename, lang, prompt, key) {
  const fd = new FormData();
  fd.append("file", blob, filename);
  fd.append("model", "whisper-1");
  fd.append("response_format", "verbose_json");
  fd.append("timestamp_granularities[]", "segment");
  fd.append("timestamp_granularities[]", "word");
  if (KNOWN.has(lang)) fd.append("language", lang);
  if (prompt) fd.append("prompt", prompt.slice(0, 800));
  const r = await fetch("https://api.openai.com/v1/audio/transcriptions", { method: "POST", headers: { Authorization: `Bearer ${key}` }, body: fd });
  if (!r.ok) {
    let m = r.status + "";
    try { m = (await r.json()).error.message; } catch {}
    if (r.status === 401) m = "OpenAI did not accept the key";
    throw new Error(m);
  }
  return r.json();
}

function wav(samples, rate) {
  const buf = new ArrayBuffer(44 + samples.length * 2), v = new DataView(buf);
  const w = (o, s) => [...s].forEach((c, i) => v.setUint8(o + i, c.charCodeAt(0)));
  w(0, "RIFF"); v.setUint32(4, 36 + samples.length * 2, true); w(8, "WAVE"); w(12, "fmt ");
  v.setUint32(16, 16, true); v.setUint16(20, 1, true); v.setUint16(22, 1, true); v.setUint32(24, rate, true);
  v.setUint32(28, rate * 2, true); v.setUint16(32, 2, true); v.setUint16(34, 16, true); w(36, "data"); v.setUint32(40, samples.length * 2, true);
  for (let i = 0; i < samples.length; i++) v.setInt16(44 + i * 2, Math.max(-1, Math.min(1, samples[i])) * 32767, true);
  return new Blob([buf], { type: "audio/wav" });
}

async function pieces(blob) {
  // decode, mix to mono 16 kHz, cut every ~10 minutes
  const ctx = new (window.AudioContext || window.webkitAudioContext)();
  const audio = await ctx.decodeAudioData(await blob.arrayBuffer());
  ctx.close();
  const rate = 16000, len = Math.ceil(audio.duration * rate);
  const off = new OfflineAudioContext(1, len, rate);
  const src = off.createBufferSource(); src.buffer = audio; src.connect(off.destination); src.start();
  const mono = (await off.startRendering()).getChannelData(0);
  const out = [];
  for (let s = 0; s < mono.length;) { const e = quietCut(mono, s + PIECE * rate, rate); out.push({ offset: s / rate, blob: wav(mono.subarray(s, e), rate) }); s = e; }
  return { out, duration: audio.duration };
}

export async function transcribe(blob, name, { lang, prompt, onPart }) {
  const key = getKey();
  if (!key) throw new Error("no key");
  const parts = blob.size <= LIMIT ? [{ offset: 0, blob }] : (await pieces(blob)).out;
  const segments = [];
  let duration = 0;
  for (let i = 0; i < parts.length; i++) {
    onPart && onPart(i + 1, parts.length);
    const res = await send(parts[i].blob, i === 0 && parts.length === 1 ? name : `part${i + 1}.wav`, lang, prompt, key);
    const off = parts[i].offset;
    const words = (res.words || []).map((w) => [off + w.start, off + w.end, " " + w.word, 1]);
    for (const s of res.segments || []) {
      const a = off + s.start, b = off + s.end;
      segments.push({ start: +a.toFixed(2), end: +b.toFixed(2), text: (s.text || "").trim(), avg_logprob: s.avg_logprob ?? 0,
        no_speech_prob: s.no_speech_prob ?? 0, words: words.filter((w) => w[0] >= a - 0.05 && w[0] < b) });
    }
    duration = Math.max(duration, off + (res.duration || 0));
  }
  return { segments, meta: { model: "whisper-1", engine: "OpenAI (own key)", language: lang, duration } };
}

export const isBig = (size) => size > LIMIT;
