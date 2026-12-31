// Small UI kit: element builder, icons, toast, sheet, menu. No framework, no build step.
export function h(tag, attrs = {}, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v == null || v === false) continue;
    if (k === "class") el.className = v;
    else if (k === "style" && typeof v === "object") Object.assign(el.style, v);
    else if (k.startsWith("on") && typeof v === "function") el.addEventListener(k.slice(2), v);
    else el.setAttribute(k, v === true ? "" : v);
  }
  for (const kid of kids.flat()) {
    if (kid == null || kid === false) continue;
    el.append(kid instanceof Node ? kid : document.createTextNode(String(kid)));
  }
  return el;
}

const P = {
  play: '<path d="M7 5v14l12-7z"/>', pause: '<path d="M8 5v14M16 5v14"/>',
  back: '<path d="M11 17l-5-5 5-5M18 17l-5-5 5-5"/>', fwd: '<path d="M13 17l5-5-5-5M6 17l5-5-5-5"/>',
  upload: '<path d="M12 16V4M7 9l5-5 5 5M5 20h14"/>', folder: '<path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>',
  laptop: '<path d="M4 6h16v10H4zM2 19h20"/>', key: '<circle cx="8" cy="15" r="4"/><path d="M11 12l9-9M17 6l3 3"/>',
  people: '<circle cx="9" cy="8" r="3.5"/><path d="M2.5 20a6.5 6.5 0 0 1 13 0M16 4.5a3.5 3.5 0 0 1 0 7M18 14a6 6 0 0 1 3.5 6"/>',
  gear: '<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.6 1.6 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.6 1.6 0 0 0-2.7 1.1V21a2 2 0 1 1-4 0v-.1a1.6 1.6 0 0 0-2.7-1.1l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.6 1.6 0 0 0-1.1-2.7H3a2 2 0 1 1 0-4h.1a1.6 1.6 0 0 0 1.1-2.7l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.6 1.6 0 0 0 2.7-1.1V3a2 2 0 1 1 4 0v.1a1.6 1.6 0 0 0 2.7 1.1l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.6 1.6 0 0 0 1.1 2.7H21a2 2 0 1 1 0 4h-.1a1.6 1.6 0 0 0-1.5 1.3z"/>',
  download: '<path d="M12 4v12M7 11l5 5 5-5M5 20h14"/>', check: '<path d="M5 12l5 5L20 7"/>', share: '<circle cx="18" cy="5" r="3"/><circle cx="6" cy="12" r="3"/><circle cx="18" cy="19" r="3"/><path d="M8.6 13.5l6.8 4M15.4 6.5l-6.8 4"/>',
  more: '<path d="M5 12h.01M12 12h.01M19 12h.01"/>', wave: '<path d="M2 12c2 0 2-4 4-4s2 8 4 8 2-8 4-8 2 8 4 8 2-4 4-4"/>', swap: '<path d="M4 8h13l-3-3M20 16H7l3 3"/>', undo: '<path d="M9 5L4 10l5 5M4 10h11a5 5 0 0 1 0 10h-3"/>',
  left: '<path d="M15 18l-6-6 6-6"/>', x: '<path d="M6 6l12 12M18 6L6 18"/>', quote: '<path d="M7 7h4v4c0 3-2 5-4 6M15 7h4v4c0 3-2 5-4 6"/>',
  book: '<path d="M4 5a2 2 0 0 1 2-2h13v16H6a2 2 0 0 0-2 2zM4 19V5"/>', moon: '<path d="M20 15A8 8 0 1 1 9 4a6 6 0 0 0 11 11z"/>', sun: '<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/>',
  star: '<path d="M12 3l2.7 5.6 6.1.9-4.4 4.3 1 6.1L12 17l-5.4 2.9 1-6.1-4.4-4.3 6.1-.9z"/>',
};
export const icon = (name, cls = "ico") => { const s = document.createElementNS("http://www.w3.org/2000/svg", "svg"); s.setAttribute("viewBox", "0 0 24 24"); s.setAttribute("class", cls); s.setAttribute("aria-hidden", "true"); s.innerHTML = P[name] || ""; return s; };

// the logo motif: a voice and three arcs of sound, "listening"
export function arcs(size = 92) {
  const s = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  s.setAttribute("viewBox", "0 0 100 100"); s.setAttribute("class", "arcs"); s.setAttribute("width", size); s.setAttribute("height", size); s.setAttribute("aria-hidden", "true");
  s.innerHTML = `<circle class="voice" cx="30" cy="56" r="7"/>
    <path class="a1" d="M44 42a20 20 0 0 1 0 28" fill="none" stroke-width="6" stroke-linecap="round"/>
    <path class="a2" d="M55 31a34 34 0 0 1 0 50" fill="none" stroke-width="6" stroke-linecap="round"/>
    <path class="a3" d="M66 20a48 48 0 0 1 0 72" fill="none" stroke-width="6" stroke-linecap="round"/>
    <path d="M80 8l2.4 5 5.5.8-4 3.9.9 5.5L80 20.6l-4.9 2.6.9-5.5-4-3.9 5.5-.8z" fill="#DB8806" stroke="none"/>`;
  return s;
}

let toastTimer;
export function toast(msg, ms = 3200, action) {
  document.querySelector(".toast")?.remove();
  const el = h("div", { class: "toast", role: "status" }, msg,
    action ? h("button", { onclick: () => { el.remove(); action.run(); } }, action.label) : null);
  document.body.append(el);
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => el.remove(), ms);
}

export function sheet(build, onClose) {
  const before = document.activeElement;
  const close = () => {
    if (!scrim.isConnected) return;
    scrim.remove(); document.removeEventListener("keydown", onKey);
    before?.isConnected && before.focus?.({ preventScroll: true });
    onClose && onClose();
  };
  const box = h("div", { class: "sheet", role: "dialog", "aria-modal": "true", tabindex: "-1" }, h("div", { class: "handle" }));
  const scrim = h("div", { class: "scrim", onpointerdown: (e) => { if (e.target === scrim) close(); } }, box);
  const onKey = (e) => {
    if (scrim !== [...document.querySelectorAll(".scrim")].pop()) return;         // only the sheet on top listens
    if (e.key === "Escape") { e.stopPropagation(); close(); }
    if (e.key === "Tab") {                                                       // keep the keyboard inside the sheet
      const f = [...box.querySelectorAll("button,input,select,textarea,a[href]")].filter((x) => !x.disabled && x.offsetParent);
      if (!f.length) return;
      const edge = e.shiftKey ? f[0] : f[f.length - 1];
      if (document.activeElement === edge || !box.contains(document.activeElement)) { e.preventDefault(); (e.shiftKey ? f[f.length - 1] : f[0]).focus(); }
    }
  };
  build(box, close);
  const title = box.querySelector("h2");
  if (title) { title.id = "sheet-title"; box.setAttribute("aria-labelledby", "sheet-title"); }
  document.body.append(scrim);
  document.addEventListener("keydown", onKey);
  (box.querySelector("[autofocus]") || box).focus({ preventScroll: true });
  return close;
}

export function confirmSheet(title, body, okLabel, cancelLabel) {
  return new Promise((resolve) => {
    let answer = false;                                    // closing the sheet any other way means no
    sheet((box, close) => box.append(h("h2", {}, title), h("p", { class: "muted" }, body),
      h("div", { class: "row end" },
        cancelLabel ? h("button", { class: "btn ghost", onclick: close }, cancelLabel) : null,
        h("button", { class: "btn green", autofocus: true, onclick: () => { answer = true; close(); } }, okLabel))), () => resolve(answer));
  });
}

export function askText(title, okLabel, cancelLabel, value = "") {
  return new Promise((resolve) => {
    let answer = "";
    sheet((box, close) => {
      const input = h("input", { type: "text", value, autofocus: true, "aria-label": title, maxlength: 60 });
      box.append(h("form", { onsubmit: (e) => { e.preventDefault(); answer = input.value.trim(); close(); } },
        h("h2", { style: { marginBottom: "12px" } }, title), input,
        h("div", { class: "row end" }, h("button", { type: "button", class: "btn ghost", onclick: close }, cancelLabel), h("button", { class: "btn green" }, okLabel))));
    }, () => resolve(answer));
  });
}

/** A small menu beside the thing that was pressed (e = the click, or a DOM element). */
export function menu(e, items) {
  document.querySelector(".menu")?.remove();
  const from = e.currentTarget || e.target || e, box = from.getBoundingClientRect?.() || { left: 0, bottom: 0 };
  const atPointer = e.type === "contextmenu" && (e.clientX || e.clientY);
  const x = atPointer ? e.clientX : box.left, y = atPointer ? e.clientY : box.bottom + 4;
  const m = h("div", { class: "menu", role: "menu" });
  const off = () => { m.remove(); removeEventListener("pointerdown", away, true); removeEventListener("keydown", key, true); };
  const away = (ev) => { if (!m.contains(ev.target)) off(); };
  const key = (ev) => {
    if (ev.key === "Escape") { ev.preventDefault(); ev.stopPropagation(); off(); from.focus?.(); }
    if (ev.key === "ArrowDown" || ev.key === "ArrowUp") {
      ev.preventDefault(); ev.stopPropagation();
      const b = [...m.querySelectorAll("button")], i = b.indexOf(document.activeElement);
      b[(i + (ev.key === "ArrowDown" ? 1 : b.length - 1)) % b.length]?.focus();
    }
    if (ev.key === "Tab") off();
  };
  for (const it of items) {
    if (!it) continue;
    if (it === "-") { m.append(h("hr")); continue; }
    m.append(h("button", { role: "menuitem", onclick: () => { off(); it.run(); } }, it.swatch ? h("span", { class: "swatch", style: `--c:${it.swatch}` }) : null,
      h("span", { class: "grow" }, it.label), it.key ? h("kbd", {}, it.key) : null));
  }
  document.body.append(m);
  const r = m.getBoundingClientRect();
  m.style.left = Math.max(8, Math.min(x, innerWidth - r.width - 8)) + "px";
  m.style.top = Math.max(8, Math.min(y, innerHeight - r.height - 8)) + "px";
  addEventListener("pointerdown", away, true); addEventListener("keydown", key, true);
  m.querySelector("button")?.focus({ preventScroll: true });
}

export function fmtTs(sec) {
  sec = Math.max(0, Math.floor(sec || 0));
  const p = (n) => String(n).padStart(2, "0");
  return `${p(Math.floor(sec / 3600))}:${p(Math.floor(sec % 3600 / 60))}:${p(sec % 60)}`;
}
export function download(name, text, type = "text/plain") {
  const a = h("a", { href: URL.createObjectURL(new Blob([text], { type: typeof text === "string" ? type + ";charset=utf-8" : type })), download: name });
  document.body.append(a); a.click(); setTimeout(() => { URL.revokeObjectURL(a.href); a.remove(); }, 1000);
}
