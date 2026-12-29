// Google Drive backend. Permission asked: drive.file — Rangnge can only see the folder the
// person picks and the files Rangnge itself creates. (So the web app creates every shared file
// first; the laptop engine only rewrites their contents, in place.)
const SCOPES = "https://www.googleapis.com/auth/drive.file openid email profile";
const API = "https://www.googleapis.com/drive/v3";
const UPLOAD = "https://www.googleapis.com/upload/drive/v3";
const FIELDS = "id,name,mimeType,size,createdTime,modifiedTime,parents,driveId,webViewLink,md5Checksum,properties";
export const FOLDER = "application/vnd.google-apps.folder";
const CHUNK = 8 * 1024 * 1024;           // uploads go in pieces of 8 MB (Google wants multiples of 256 KB)

const scripts = {};
function loadScript(src) {
  return scripts[src] ||= new Promise((ok, fail) => {
    const s = document.createElement("script");
    s.src = src; s.async = true; s.onload = ok;
    s.onerror = () => { delete scripts[src]; s.remove(); fail(new Error("could not load " + src)); };
    document.head.append(s);
  });
}
const wait = (ms) => new Promise((r) => setTimeout(r, ms));

/** Google lets a page work for about an hour, then wants to be asked again. That opens a small window,
 *  which browsers only allow right after a tap, so background saving must not try it by itself. */
export class NeedsSignIn extends Error { constructor() { super("Google sign-in needs refreshing"); this.code = "signin"; } }

export class DriveBackend {
  constructor(cfg) {
    this.cfg = cfg;
    this.token = null;
    this.expires = 0;
    this.user = null;
    this.kind = "drive";
  }
  get configured() { return !!this.cfg.googleClientId; }

  async init() {
    await loadScript("https://accounts.google.com/gsi/client");
    this.client = google.accounts.oauth2.initTokenClient({
      client_id: this.cfg.googleClientId, scope: SCOPES, callback: () => {},
    });
  }

  _request(prompt) {
    return new Promise((ok, fail) => {
      this.client.callback = (r) => {
        if (r.error) return fail(new Error(r.error_description || r.error));
        this.token = r.access_token;
        this.expires = Date.now() + (r.expires_in - 120) * 1000;
        ok(this.token);
      };
      this.client.error_callback = (e) => fail(new Error(e.message || e.type || "sign-in closed"));
      this.client.requestAccessToken({ prompt });
    });
  }

  async signIn() {
    if (!this.client) await this.init();
    await this._request(localStorage.getItem("rangnge.signedIn") ? "" : "consent");
    localStorage.setItem("rangnge.signedIn", "1");
    const r = await fetch("https://www.googleapis.com/oauth2/v3/userinfo", { headers: { Authorization: `Bearer ${this.token}` } });
    this.user = r.ok ? await r.json() : { email: "" };
    return this.user;
  }

  signOut() {
    if (this.token && window.google) google.accounts.oauth2.revoke(this.token, () => {});
    this.token = null; this.user = null;
    localStorage.removeItem("rangnge.signedIn");
  }

  /** Ask Google again; call this from a tap. */
  async renew() { await this._request(""); }

  async tok(quiet) {
    if (this.token && Date.now() < this.expires) return this.token;
    if (quiet || (navigator.userActivation && !navigator.userActivation.isActive)) throw new NeedsSignIn();
    await (this.renewing ||= this.renew().finally(() => { this.renewing = null; }));
    return this.token;
  }

  /** One Drive call. Short hiccups (busy server, dropped connection) are tried again; `quiet` = never open a sign-in window. */
  async api(path, opt = {}, base = API) {
    const { quiet, ...init } = opt;
    const url = base + path + (path.includes("?") ? "&" : "?") + "supportsAllDrives=true";
    const again = !init.method || init.method === "GET" || init.method === "PATCH" || init.method === "DELETE";   // safe to repeat; making a file is not
    for (let i = 0; ; i++) {
      let r;
      const token = await this.tok(quiet);
      try { r = await fetch(url, { ...init, headers: { Authorization: `Bearer ${token}`, ...(init.headers || {}) } }); }
      catch (e) {
        if (again && i < 2) { await wait(800 * 2 ** i); continue; }
        const err = new Error("no connection"); err.code = "offline"; throw err;
      }
      if (r.ok) return r;
      if (r.status === 401 && i < 2) { if (this.token === token) this.expires = 0; continue; }     // key ended early
      let msg = r.status + "", reason = "";
      try { const j = (await r.json()).error; msg = j.message; reason = j.errors?.[0]?.reason || ""; } catch {}
      const busy = r.status === 429 || r.status >= 500 || /rateLimitExceeded/i.test(reason);
      if (busy && (again || r.status === 429) && i < 3) { await wait(1000 * 2 ** i + Math.random() * 400); continue; }
      const e = new Error(msg); e.status = r.status; throw e;
    }
  }

  // ---------- folders and files
  async createFolder(name, parentId) {
    const body = { name, mimeType: FOLDER, ...(parentId ? { parents: [parentId] } : {}) };
    return (await this.api(`/files?fields=${FIELDS}`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) })).json();
  }

  async getMeta(id, opt) { return (await this.api(`/files/${id}?fields=${FIELDS},trashed`, opt)).json(); }

  async list(folderId) {
    const q = encodeURIComponent(`'${folderId}' in parents and trashed = false`);
    let out = [], page = "";
    do {
      const r = await (await this.api(`/files?q=${q}&fields=nextPageToken,files(${FIELDS})&pageSize=1000&includeItemsFromAllDrives=true${page ? "&pageToken=" + page : ""}`)).json();
      out = out.concat(r.files || []);
      page = r.nextPageToken;
    } while (page);
    return out;
  }

  async readText(id) { return (await this.api(`/files/${id}?alt=media`)).text(); }
  async readBlob(id, onProgress) {
    const r = await this.api(`/files/${id}?alt=media`), total = +r.headers.get("Content-Length");
    if (!onProgress || !total || !r.body) return r.blob();
    const parts = [], rd = r.body.getReader();
    let got = 0;
    for (;;) { const { done, value } = await rd.read(); if (done) break; parts.push(value); got += value.length; onProgress(Math.min(1, got / total)); }
    return new Blob(parts, { type: r.headers.get("Content-Type") || "" });
  }

  async createText(folderId, name, text, mime = "text/plain") {
    const meta = { name, parents: [folderId], mimeType: mime };
    const b = "rangnge" + Math.random().toString(36).slice(2);
    const body = `--${b}\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n${JSON.stringify(meta)}\r\n--${b}\r\nContent-Type: ${mime}; charset=UTF-8\r\n\r\n${text}\r\n--${b}--`;
    return (await this.api(`/files?uploadType=multipart&fields=${FIELDS}`, { method: "POST", headers: { "Content-Type": `multipart/related; boundary=${b}` }, body }, UPLOAD)).json();
  }

  async updateText(id, text, mime = "text/plain", { quiet } = {}) {
    return (await this.api(`/files/${id}?uploadType=media&fields=${FIELDS}`, { method: "PATCH", quiet, headers: { "Content-Type": `${mime}; charset=UTF-8` }, body: text }, UPLOAD)).json();
  }

  /** Upload in pieces. When the connection drops, it asks Google how much arrived and goes on from there. */
  async upload(folderId, file, onProgress, { name = file.name } = {}) {
    const init = await fetch(`${UPLOAD}/files?uploadType=resumable&supportsAllDrives=true&fields=${FIELDS}`, {
      method: "POST",
      headers: { Authorization: `Bearer ${await this.tok()}`, "Content-Type": "application/json; charset=UTF-8",
        "X-Upload-Content-Type": file.type || "application/octet-stream", "X-Upload-Content-Length": String(file.size) },
      body: JSON.stringify({ name, parents: [folderId], mimeType: file.type || undefined }),
    });
    if (!init.ok) throw new Error("upload refused (" + init.status + ")");
    const loc = init.headers.get("Location");
    let at = 0, tries = 0;
    for (;;) {
      const r = await put(loc, file.slice(at, at + CHUNK), at, file.size, (n) => onProgress && onProgress((at + n) / file.size));
      if (r.status === 200 || r.status === 201) return JSON.parse(r.text);
      if (r.status === 308) { const now = r.received; if (now > at) tries = 0; at = now; if (tries++ < 8) continue; }
      if (r.status === 404 || r.status === 410) throw new Error("Google closed this upload; please add the file again");
      if (r.status && r.status < 500 && r.status !== 429 && r.status !== 308) throw new Error("upload failed (" + r.status + ")");
      if (++tries > 8) throw new Error("the connection kept dropping during upload");
      onProgress && onProgress(at / file.size, true);
      if (navigator.onLine === false) await Promise.race([new Promise((ok) => addEventListener("online", ok, { once: true })), wait(60000)]);
      else await wait(Math.min(30000, 1000 * 2 ** tries));
      const q = await put(loc, null, 0, file.size);                       // how much is already there?
      if (q.status === 200 || q.status === 201) return JSON.parse(q.text);
      if (q.status === 308) at = q.received;
    }
  }

  // share one file with the engine account (only the files of an order, never the whole folder)
  async share(fileId, email, role = "writer") {
    return (await this.api(`/files/${fileId}/permissions?sendNotificationEmail=false&fields=id`, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ role, type: "user", emailAddress: email }),
    })).json();
  }

  /** Take the engine's access away again once its work is back. Files in shared drives keep the drive's own members. */
  async unshare(fileId, email) {
    const r = await (await this.api(`/files/${fileId}/permissions?fields=permissions(id,emailAddress,role,permissionDetails(inherited))`)).json();
    for (const p of r.permissions || []) {
      if ((p.emailAddress || "").toLowerCase() !== email.toLowerCase() || p.role === "owner") continue;
      if (p.permissionDetails?.length && p.permissionDetails.every((d) => d.inherited)) continue;
      await this.api(`/files/${fileId}/permissions/${p.id}`, { method: "DELETE" });
    }
  }

  // public file properties: how the engine finds orders meant for it
  async setProperties(fileId, props) {
    return (await this.api(`/files/${fileId}?fields=id`, { method: "PATCH", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ properties: props }) })).json();
  }

  // ---------- Google Picker: the only way the person grants Rangnge an existing folder/file
  async picker({ folders = false, mimeTypes = "", multi = false, title = "" } = {}) {
    await loadScript("https://apis.google.com/js/api.js");
    await new Promise((ok) => gapi.load("picker", ok));
    const tok = await this.tok();
    return new Promise((ok) => {
      const P = google.picker;
      const mine = new P.DocsView(P.ViewId.DOCS).setIncludeFolders(true).setOwnedByMe(true);
      const drives = new P.DocsView(P.ViewId.DOCS).setIncludeFolders(true).setEnableDrives(true);
      const shared = new P.DocsView(P.ViewId.DOCS).setIncludeFolders(true).setOwnedByMe(false);
      for (const v of [mine, drives, shared]) {
        if (folders) v.setSelectFolderEnabled(true).setMimeTypes(FOLDER);
        else if (mimeTypes) v.setMimeTypes(mimeTypes);
      }
      const b = new P.PickerBuilder().setOAuthToken(tok).setDeveloperKey(this.cfg.googleApiKey).setAppId(this.cfg.googleAppId)
        .addView(mine).addView(drives).addView(shared).setTitle(title)
        .setCallback((d) => {
          if (d.action === P.Action.PICKED) ok(d.docs.map((x) => ({ id: x.id, name: x.name, mimeType: x.mimeType, driveId: x.driveId })));
          else if (d.action === P.Action.CANCEL) ok([]);
        });
      if (multi) b.enableFeature(P.Feature.MULTISELECT_ENABLED);
      if (folders || multi) b.enableFeature(P.Feature.SUPPORT_DRIVES);
      b.build().setVisible(true);
    });
  }
}

function put(url, body, from, total, onProgress) {
  return new Promise((ok) => {
    const x = new XMLHttpRequest();
    x.open("PUT", url);
    x.setRequestHeader("Content-Range", body && body.size ? `bytes ${from}-${from + body.size - 1}/${total}` : `bytes */${total}`);
    if (body && onProgress) x.upload.onprogress = (e) => onProgress(e.loaded);
    x.onload = () => { const m = /-(\d+)$/.exec(x.getResponseHeader("Range") || ""); ok({ status: x.status, text: x.responseText, received: m ? +m[1] + 1 : 0 }); };
    x.onerror = x.ontimeout = () => ok({ status: 0 });
    x.timeout = 10 * 60 * 1000;
    x.send(body);
  });
}
