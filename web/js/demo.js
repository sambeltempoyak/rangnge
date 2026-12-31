// A pretend Drive in memory, so the app can be explored before Google is connected.
// The interview below is invented for the demo.
const sample = `---
source: "wawancara-penenun.m4a"
transcribed: 2026-11-27 09:12
model: large-v3-turbo
engine: this computer
language: id
duration: 00:02:10
speakers: 3
status: draft
tags: [transcript]
---

# wawancara-penenun

[00:00:02] **Speaker 1:** Selamat pagi, Ibu. Terima kasih sudah mau ngobrol pagi ini.
[00:00:07] **Speaker 2:** Pagi. Silakan, duduk saja di sini, dekat alat tenun.
[00:00:13] **Speaker 1:** Sejak kapan Ibu mulai menenun?
[00:00:17] **Speaker 2:** Dari kecil. Mama yang ajar, waktu itu saya masih kelas tiga.
[00:00:25] **Speaker 2:** Benangnya dulu kami pintal sendiri, warnanya dari akar mengkudu.
[00:00:34] **Speaker 3:** Sekarang lebih banyak beli benang di pasar, lebih cepat.
[00:00:41] **Speaker 1:** Motif yang Ibu buat ini, ada namanya?
[00:00:46] **Speaker 2:** Ada. Tapi motif ini tidak sembarang orang boleh pakai.
[00:00:53] **Speaker 2:** Ini untuk acara adat saja, bukan untuk dijual.
[00:01:02] **Speaker 3:** Kalau yang untuk tamu, motifnya lain, lebih sederhana.
[00:01:10] **Speaker 1:** Apakah anak-anak muda masih mau belajar?
[00:01:15] **Speaker 2:** Ada yang mau, ada yang lebih suka kerja di kota.
[00:01:23] **Speaker 3:** Tapi kalau ada pesta, semua pulang, semua pakai kain.
[00:01:31] **Speaker 1:** Baik, Ibu. Nanti saya foto alat tenunnya, boleh?
[00:01:36] **Speaker 2:** Boleh, boleh.
`;

const sidecar = {
  app: "Rangnge", version: 1, source: "wawancara-penenun.m4a",
  result: {
    meta: { model: "large-v3-turbo", engine: "this computer", language: "id", duration: 130 },
    segments: sample.split("\n").filter((l) => l.startsWith("[")).map((l) => {          // invented word times, evenly spread
      const [, m, sec, text] = /^\[00:(\d\d):(\d\d)\] \*\*[^*]+\*\* (.*)$/.exec(l), start = +m * 60 + +sec, unsure = start === 25 || start === 46;
      const ws = text.replace("mengkudu", "menkudu").replace("Motif", "Motip").replace("motif ini", "motip ini").split(" ");
      return { start, end: start + ws.length * 0.45, text: ws.join(" "), avg_logprob: unsure ? -1.3 : -0.3, no_speech_prob: 0.01, words: ws.map((w, i) => [start + i * 0.45, start + i * 0.45 + 0.4, " " + w, unsure ? 0.4 : 0.9]) };
    }),
    voices: {
      "Speaker 1": { seconds: 22, sample: [2, 7] },
      "Speaker 2": { seconds: 51, sample: [17, 25], suggestion: ["Ibu Rambu", 0.81, "strong"] },
      "Speaker 3": { seconds: 19, sample: [34, 41], suggestion: ["Kak Ningsih", 0.52, "maybe"] },
    },
  },
};

const project = {
  app: "Rangnge", version: 1, glossary: [["mengkudu", "mengkudu (Morinda)"]], vocabulary: ["tenun", "kabisu", "marapu"],
  speakers: [{ name: "Ejak", colour: "#465A0C", role: "interviewer", code: "R01" }, { name: "Ibu Rambu", colour: "#DB8806", role: "weaver", code: "P01" },
    { name: "Kak Ningsih", colour: "#785E44", role: "weaver", code: "P02" }],
  settings: { voice_library: true, auto_assign_voices: false },
};

let n = 0;
const id = () => "demo" + (++n);
function file(name, mimeType, content, extra = {}) {
  return { id: id(), name, mimeType, size: content ? String(content.length) : "48211000", createdTime: new Date().toISOString(), modifiedTime: new Date().toISOString(), properties: {}, content, ...extra };
}

export class DemoBackend {
  constructor() {
    this.kind = "demo";
    this.user = { email: "tamu@contoh.id", name: "Tamu" };
    this.root = { id: "demo-root", name: "Rangnge (demo)", mimeType: "application/vnd.google-apps.folder" };
    const t0 = Date.now() - 60000;
    this.files = [
      file("wawancara-penenun.m4a", "audio/mp4", null, { duration: 130 }),
      file("wawancara-penenun.transcript.md", "text/markdown", sample),
      file("wawancara-penenun.rangnge.json", "application/json", JSON.stringify(sidecar)),
      file("diskusi-kelompok-desa.mp3", "audio/mpeg", null),
      file("diskusi-kelompok-desa.rangnge.json", "application/json", JSON.stringify({ app: "Rangnge", version: 2,
        history: [{ at: new Date(t0).toISOString(), what: "ordered from laptop Ejak", by: "tamu@contoh.id" }, { at: new Date(t0 + 20000).toISOString(), what: "downloaded to the engine", by: "Rangnge engine (PARADISAEA)" }],
        order: { description: "Diskusi kelompok, enam orang (contoh)", by: { name: "Tamu", email: "tamu@contoh.id" } }, status: { state: "downloaded", engine: "PARADISAEA", updated: new Date(t0).toISOString() } }),
        { properties: { rangnge_state: "downloaded", rangnge_empty: "1" } }),
      file("diskusi-kelompok-desa.transcript.md", "text/markdown", "---\nstatus: queued\n---\n"),
      file("catatan-suara-pasar.m4a", "audio/mp4", null),
      file("rangnge-project.json", "application/json", JSON.stringify(project)),
    ];
  }
  get configured() { return true; }
  async signIn() { return this.user; }
  signOut() {}
  async createFolder(name) { return { ...this.root, name }; }
  async getMeta(fid) { return this.files.find((f) => f.id === fid) || this.root; }
  async list() { return this.files.map(({ content, ...f }) => f); }
  async readText(fid) { const f = this.files.find((x) => x.id === fid); if (!f) throw new Error("not found"); return f.content || ""; }
  async readBlob() { return null; }
  async createText(_folder, name, text, mime) { const f = file(name, mime, text); this.files.push(f); return f; }
  async updateText(fid, text) { const f = this.files.find((x) => x.id === fid); f.content = text; f.modifiedTime = new Date().toISOString(); return f; }
  async upload(_folder, f, onProgress, { name = f.name } = {}) {
    for (let p = 0; p <= 1; p += 0.25) { onProgress && onProgress(p); await new Promise((r) => setTimeout(r, 160)); }
    const x = file(name, f.type || "audio/mpeg", null); this.files.push(x); return x;
  }
  async share() { return { id: "perm" }; }
  async setProperties(fid, props) { const f = this.files.find((x) => x.id === fid); f.properties = { ...f.properties, ...props }; return {}; }
  async unshare() {}
  async renew() {}
  async picker() { return []; }
}
