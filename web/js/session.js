// One open transcript and the job of getting it safely into Drive.
// It holds on to its own file, so opening another recording can never send words to the wrong one, and it
// looks before it writes: if the file changed somewhere else, the person is asked and both versions are kept.
export class Session {
  constructor({ backend, doc, tx, md5, serialize, onState, onFirstSave, onConflict, delay = 2000, retry = 20000 }) {
    Object.assign(this, { backend, doc, tx, md5, serialize, onState, onFirstSave, onConflict, delay, retry });
    this.dirty = false; this.saving = false; this.problem = ""; this.rev = 0; this.saved = 0;
    this.reviewed = new Set();        // unsure lines the person has already worked on
    this.steps = [];                  // for undo
    this.queue = Promise.resolve(true);
  }

  touch() {
    this.rev++; this.dirty = true;
    clearTimeout(this.timer);
    this.timer = setTimeout(() => this.save(), this.delay);
    this.onState(this);
  }

  /** Resolves to true when everything typed so far is in Drive. One save at a time, always the newest words. */
  save({ quiet = true } = {}) {
    clearTimeout(this.timer);
    if (this.dropped) return Promise.resolve(false);
    return (this.queue = this.queue.then(() => this._save(quiet)));
  }

  async _save(quiet) {
    if (!this.dirty || this.dropped) return !this.dirty;
    const rev = this.rev;
    this.saving = true; this.onState(this);
    try {
      const remote = await this.backend.getMeta(this.tx.id, { quiet });
      if (this.md5 && remote.md5Checksum && remote.md5Checksum !== this.md5) {
        if (await this.onConflict(await this.backend.readText(this.tx.id)) === "theirs") { this.drop(); return true; }
      }
      const f = await this.backend.updateText(this.tx.id, this.serialize(), "text/markdown", { quiet });
      this.md5 = f?.md5Checksum;
      if (this.rev === rev) this.dirty = false;
      this.problem = "";
      if (!this.saved++) this.onFirstSave && this.onFirstSave();
      if (this.dirty) this.timer = setTimeout(() => this.save(), this.delay);
      return !this.dirty;
    } catch (e) {
      this.problem = e.code || "error";
      console.warn("not saved yet", e);
      if (this.problem !== "signin") this.timer = setTimeout(() => this.save(), this.retry);     // sign-in needs a tap; the rest is tried again
      return false;
    } finally { this.saving = false; this.onState(this); }
  }

  drop() { this.dropped = true; this.dirty = false; this.problem = ""; clearTimeout(this.timer); this.onState(this); }

  /** Remember how the lines were. Typing in one line counts as one step until you pause or move on. */
  remember(kind, line) {
    const now = Date.now(), last = this.steps[this.steps.length - 1];
    if (kind === "typing" && last?.line === line && now - last.at < 4000) { last.at = now; return; }
    this.steps.push({ line: kind === "typing" ? line : null, at: now, lines: this.doc.lines.map((l) => ({ ref: l, t: l.t, spk: l.spk, text: l.text })) });
    if (this.steps.length > 60) this.steps.shift();
  }
  undo() {
    const s = this.steps.pop();
    if (!s) return false;
    this.doc.lines = s.lines.map(({ ref, ...v }) => Object.assign(ref, v));
    this.touch();
    return true;
  }
}

/** Plain-text editing in a contenteditable: pasted formatting and stray markup never get in. */
export function editText(el, onChange) {
  try { el.contentEditable = "plaintext-only"; } catch { /* older browsers: the paste handler below does it */ }
  el.addEventListener("input", () => onChange(read(el)));
  el.addEventListener("paste", (e) => {
    e.preventDefault();
    const text = (e.clipboardData?.getData("text/plain") || "").replace(/\s*\r?\n\s*/g, " ");
    document.execCommand("insertText", false, text);
  });
  el.addEventListener("drop", (e) => e.preventDefault());
}
const read = (el) => (el.querySelector?.("br,div") ? el.innerText : el.textContent).replace(/\u00a0/g, " ").replace(/\n$/, "");
