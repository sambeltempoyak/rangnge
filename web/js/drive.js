// Google Drive backend. Permission asked: drive.file — Rangnge can only see the folder the
// person picks and the files Rangnge itself creates. (So the web app creates every shared file
// first; the laptop engine only rewrites their contents, in place.)
const SCOPES = "https://www.googleapis.com/auth/drive.file openid email profile";
const API = "https://www.googleapis.com/drive/v3";
const UPLOAD = "https://www.googleapis.com/upload/drive/v3";
const FIELDS = "id,name,mimeType,size,createdTime,modifiedTime,parents,driveId,webViewLink";
export const FOLDER = "application/vnd.google-apps.folder";

function loadScript(src) {
  return new Promise((ok, fail) => {
    if (document.querySelector(`script[src="${src}"]`)) return ok();
    const s = document.createElement("script");
    s.src = src; s.async = true; s.onload = ok; s.onerror = () => fail(new Error("could not load " + src));
    document.head.append(s);
  });
}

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

  async tok() {
    if (!this.token || Date.now() > this.expires) await this._request("");
    return this.token;
  }

  async api(path, opt = {}, base = API) {
    const url = base + path + (path.includes("?") ? "&" : "?") + "supportsAllDrives=true";
    const r = await fetch(url, { ...opt, headers: { Authorization: `Bearer ${await this.tok()}`, ...(opt.headers || {}) } });
    if (!r.ok) {
      let msg = r.status + "";
      try { msg = (await r.json()).error.message; } catch {}
      const e = new Error(msg); e.status = r.status; throw e;
    }
    return r;
  }

  // ---------- folders and files
  async createFolder(name, parentId) {
    const body = { name, mimeType: FOLDER, ...(parentId ? { parents: [parentId] } : {}) };
    return (await this.api(`/files?fields=${FIELDS}`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) })).json();
  }

  async getMeta(id) { return (await this.api(`/files/${id}?fields=${FIELDS}`)).json(); }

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
  async readBlob(id) { return (await this.api(`/files/${id}?alt=media`)).blob(); }

  async createText(folderId, name, text, mime = "text/plain") {
    const meta = { name, parents: [folderId], mimeType: mime };
    const b = "rangnge" + Math.random().toString(36).slice(2);
    const body = `--${b}\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n${JSON.stringify(meta)}\r\n--${b}\r\nContent-Type: ${mime}; charset=UTF-8\r\n\r\n${text}\r\n--${b}--`;
    return (await this.api(`/files?uploadType=multipart&fields=${FIELDS}`, { method: "POST", headers: { "Content-Type": `multipart/related; boundary=${b}` }, body }, UPLOAD)).json();
  }

  async updateText(id, text, mime = "text/plain") {
    return (await this.api(`/files/${id}?uploadType=media&fields=${FIELDS}`, { method: "PATCH", headers: { "Content-Type": `${mime}; charset=UTF-8` }, body: text }, UPLOAD)).json();
  }

  async upload(folderId, file, onProgress) {
    const tok = await this.tok();
    const init = await fetch(`${UPLOAD}/files?uploadType=resumable&supportsAllDrives=true&fields=${FIELDS}`, {
      method: "POST",
      headers: { Authorization: `Bearer ${tok}`, "Content-Type": "application/json; charset=UTF-8",
        "X-Upload-Content-Type": file.type || "application/octet-stream", "X-Upload-Content-Length": String(file.size) },
      body: JSON.stringify({ name: file.name, parents: [folderId], mimeType: file.type || undefined }),
    });
    if (!init.ok) throw new Error("upload refused (" + init.status + ")");
    const loc = init.headers.get("Location");
    return new Promise((ok, fail) => {
      const x = new XMLHttpRequest();
      x.open("PUT", loc);
      x.upload.onprogress = (e) => e.lengthComputable && onProgress && onProgress(e.loaded / e.total);
      x.onload = () => (x.status < 300 ? ok(JSON.parse(x.responseText)) : fail(new Error("upload failed (" + x.status + ")")));
      x.onerror = () => fail(new Error("the connection dropped during upload"));
      x.send(file);
    });
  }

  // share one file with the engine account (only the files of an order, never the whole folder)
  async share(fileId, email, role = "writer") {
    return (await this.api(`/files/${fileId}/permissions?sendNotificationEmail=false&fields=id`, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ role, type: "user", emailAddress: email }),
    })).json();
  }

  // public file properties: how the engine finds orders meant for it
  async setProperties(fileId, props) {
    return (await this.api(`/files/${fileId}?fields=id`, { method: "PATCH", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ properties: props }) })).json();
  }

  async sharedWith(fileId) {
    try {
      const r = await (await this.api(`/files/${fileId}/permissions?fields=permissions(emailAddress,role,type)`)).json();
      return (r.permissions || []).map((p) => (p.emailAddress || "").toLowerCase());
    } catch { return null; }      // shared drives may hide this; treat as unknown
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
