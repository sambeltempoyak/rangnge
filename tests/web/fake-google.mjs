// A pretend Google for browser tests: sign-in, Drive v3 and resumable upload, answered from memory.
// Nothing leaves this machine. Faults can be switched on to see how the app behaves on a bad day.
import crypto from "node:crypto";
const md5 = (b) => crypto.createHash("md5").update(b).digest("hex");

export class FakeGoogle {
  constructor() { this.files = new Map(); this.n = 0; this.log = []; this.fault = {}; this.uploads = new Map(); this.tokens = 0; this.expiresIn = 3600; this.me = "berta@example.org"; }
  add(name, content = "", { parents = ["F"], mimeType = "text/plain", properties = {}, ...x } = {}) {
    const id = x.id || "f" + (++this.n), at = new Date(Date.now() - 1e6 + this.n * 1000).toISOString();
    this.files.set(id, { id, name, mimeType, parents, properties, createdTime: at, modifiedTime: at, body: Buffer.from(content), permissions: [{ id: "me", emailAddress: this.me, role: "owner" }], ...x });
    return id;
  }
  text(name) { return this.named(name)?.body.toString(); }
  named(name) { return [...this.files.values()].find((f) => f.name === name); }
  meta(f) { const { body, permissions, ...m } = f; return { ...m, size: String(body.length), md5Checksum: md5(body) }; }

  async attach(page) {
    await page.addInitScript(() => {
      window.__popups = 0;
      window.google = { accounts: { oauth2: { revoke() {}, initTokenClient: () => { const c = { requestAccessToken() {
        window.__popups++;
        fetch("https://www.googleapis.com/fake-token").then((r) => r.json()).then((j) => c.callback(j));
      } }; return c; } } } };
    });
    await page.route("https://accounts.google.com/**", (r) => r.fulfill({ contentType: "text/javascript", body: "" }));
    await page.route("https://www.googleapis.com/**", (r) => this.answer(r));
  }

  async answer(route) {
    const q = route.request(), u = new URL(q.url()), m = q.method(), p = u.pathname;
    const cors = { "Access-Control-Allow-Origin": "*", "Access-Control-Allow-Headers": "*", "Access-Control-Allow-Methods": "*", "Access-Control-Expose-Headers": "*, Range, Location" };
    const json = (d, status = 200) => route.fulfill({ status, headers: cors, contentType: "application/json", body: JSON.stringify(d) });
    if (m === "OPTIONS") return route.fulfill({ status: 204, headers: cors });
    this.log.push(`${m} ${p}`);
    if (p === "/fake-token") return json({ access_token: "tok" + (++this.tokens), expires_in: this.expiresIn });
    if (this.fault.offline) return route.abort();
    if (this.fault.status && this.fault.count-- > 0) return json({ error: { message: "try later", errors: [] } }, this.fault.status);
    if (p === "/oauth2/v3/userinfo") return json({ email: this.me, name: "Berta" });
    if (this.delay) await new Promise((r) => setTimeout(r, this.delay(p, m) || 0));
    if (p.startsWith("/upload/") && u.searchParams.get("uploadType") === "resumable") {
      const id = "u" + (++this.n); this.uploads.set(id, { meta: JSON.parse(q.postData()), got: Buffer.alloc(0) });
      return route.fulfill({ status: 200, headers: { ...cors, Location: "https://www.googleapis.com/session/" + id } });
    }
    if (p.startsWith("/session/")) {
      const s = this.uploads.get(p.split("/")[2]), range = q.headers()["content-range"], body = q.postDataBuffer(), total = +range.split("/")[1];
      if (body?.length) {
        if (this.fault.dropChunk && this.fault.dropChunk-- > 0) { s.got = Buffer.concat([s.got, body.subarray(0, 262144)]); return route.abort(); }
        const from = +/bytes (\d+)-/.exec(range)[1];
        if (from !== s.got.length) return json({ error: { message: `gap: ${from} != ${s.got.length}` } }, 400);
        s.got = Buffer.concat([s.got, body]);
      }
      if (s.got.length < total) return route.fulfill({ status: 308, headers: { ...cors, ...(s.got.length ? { Range: `bytes=0-${s.got.length - 1}` } : {}) } });
      const id = this.add(s.meta.name, "", { parents: s.meta.parents, mimeType: s.meta.mimeType }); this.files.get(id).body = s.got;
      return json(this.meta(this.files.get(id)));
    }
    if (p.startsWith("/upload/") && m === "POST") {
      const raw = q.postData(), b = raw.slice(0, raw.indexOf("\r\n")), parts = raw.split(b).slice(1, 3).map((x) => x.slice(x.indexOf("\r\n\r\n") + 4, -2));
      const d = JSON.parse(parts[0]); return json(this.meta(this.files.get(this.add(d.name, parts[1], d))));
    }
    const id = p.match(/\/files\/([^/]+)/)?.[1], f = this.files.get(id);
    if (id && !f) return json({ error: { message: "File not found" } }, 404);
    if (p.startsWith("/upload/")) { f.body = q.postDataBuffer() || Buffer.alloc(0); f.modifiedTime = new Date().toISOString(); return json(this.meta(f)); }
    if (p.includes("/permissions")) {
      if (m === "GET") return json({ permissions: f.permissions });
      if (m === "DELETE") { f.permissions = f.permissions.filter((x) => x.id !== p.split("/").pop()); return route.fulfill({ status: 204, headers: cors }); }
      if (this.fault.noShare) return json({ error: { message: "sharing is not allowed here" } }, 403);
      const d = JSON.parse(q.postData()); f.permissions.push({ id: "p" + (++this.n), ...d }); return json({ id: "p" });
    }
    if (!id && m === "GET") { const folder = /'([^']+)' in parents/.exec(u.searchParams.get("q"))[1]; return json({ files: [...this.files.values()].filter((x) => x.parents.includes(folder)).map((x) => this.meta(x)) }); }
    if (!id && m === "POST") return json(this.meta(this.files.get(this.add(JSON.parse(q.postData()).name, "", { ...JSON.parse(q.postData()), parents: [] }))));
    if (m === "PATCH") { const d = JSON.parse(q.postData()); f.properties = { ...f.properties, ...d.properties }; return json({ id }); }
    if (u.searchParams.get("alt") === "media") return route.fulfill({ status: 200, headers: cors, contentType: f.mimeType, body: f.body });
    return json(this.meta(f));
  }
}
