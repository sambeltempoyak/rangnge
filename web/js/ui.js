// Small UI kit: element builder, icons, toast, sheet, menu. No framework, no build step.
export function h(tag, attrs = {}, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v == null || v === false) continue;
    if (k === "class") el.className = v;
    else if (k === "style" && typeof v === "object") Object.assign(el.style, v);
    else if (k.startsWith("on") && typeof v === "function") el.addEventListener(k.slice(2), v);
    else if (k === "html") el.innerHTML = v;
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
export function toast(msg, ms = 3200) {
  document.querySelector(".toast")?.remove();
  const el = h("div", { class: "toast", role: "status" }, msg);
  document.body.append(el);
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => el.remove(), ms);
}

export function sheet(build) {
  const close = () => scrim.remove();
  const box = h("div", { class: "sheet", role: "dialog", "aria-modal": "true" }, h("div", { class: "handle" }));
  const scrim = h("div", { class: "scrim", onclick: (e) => { if (e.target === scrim) close(); } }, box);
  build(box, close);
  document.body.append(scrim);
  const onKey = (e) => { if (e.key === "Escape") { close(); document.removeEventListener("keydown", onKey); } };
  document.addEventListener("keydown", onKey);
  return close;
}

export function confirmSheet(title, body, okLabel, cancelLabel) {
  return new Promise((resolve) => {
    sheet((box, close) => {
      const done = (v) => { close(); resolve(v); };
      box.append(h("h2", {}, title), h("p", { class: "muted" }, body),
        h("div", { class: "row", style: { justifyContent: "flex-end", marginTop: "14px" } },
          h("button", { class: "btn ghost", onclick: () => done(false) }, cancelLabel),
          h("button", { class: "btn green", onclick: () => done(true) }, okLabel)));
    });
  });
}

export function menu(x, y, items) {
  document.querySelector(".menu")?.remove();
  const m = h("div", { class: "menu", role: "menu" });
  for (const it of items) {
    if (it === "-") { m.append(h("hr")); continue; }
    m.append(h("button", { role: "menuitem", onclick: () => { m.remove(); it.run(); } }, it.swatch ? h("span", { class: "swatch", style: `--c:${it.swatch}` }) : null, it.label));
  }
  document.body.append(m);
  const r = m.getBoundingClientRect();
  m.style.left = Math.min(x, innerWidth - r.width - 8) + "px";
  m.style.top = Math.min(y, innerHeight - r.height - 8) + "px";
  setTimeout(() => document.addEventListener("click", function off(e) { if (!m.contains(e.target)) { m.remove(); document.removeEventListener("click", off); } }), 0);
}

export function fmtTs(sec) {
  sec = Math.max(0, Math.floor(sec || 0));
  const p = (n) => String(n).padStart(2, "0");
  return `${p(Math.floor(sec / 3600))}:${p(Math.floor(sec % 3600 / 60))}:${p(sec % 60)}`;
}
export function download(name, text, type = "text/plain") {
  const a = h("a", { href: URL.createObjectURL(new Blob([text], { type: type + ";charset=utf-8" })), download: name });
  document.body.append(a); a.click(); setTimeout(() => { URL.revokeObjectURL(a.href); a.remove(); }, 1000);
}
