"""The transcript as lines, and everything both apps work out from it.

A twin of web/js/transcript.js: the same names, the same answers. tests/shared holds one conversation
that both must agree on (desktop/tests/test_transcript.py and tests/web/unit.test.mjs).
Plain data in, plain data out: no window, no files, no network.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field, replace

from core import _glossary_patterns, _keep_case, _sub, fmt_ts

_TS = re.compile(r"^\s*\[(\d{1,2}):(\d{2}):(\d{2})\]\s?")
_SPK = re.compile(r"^\*\*([^*\n]{1,60}?):\*\*\s?")


@dataclass
class Line:
    t: float
    spk: str | None
    text: str


@dataclass
class Doc:
    front: list[str] = field(default_factory=list)
    title: str = ""
    lines: list[Line] = field(default_factory=list)
    extra: list[str] = field(default_factory=list)


def parse(md: str) -> Doc:
    rows = (md or "").removeprefix("\ufeff").replace("\r", "").split("\n")
    d, i = Doc(), 0
    if rows[0].strip() == "---":
        end = next((k for k in range(1, len(rows)) if rows[k].strip() == "---"), 0)
        if end:                                       # an unclosed block is not front matter
            d.front, i = rows[1:end], end + 1
    for row in rows[i:]:
        if not d.title and not d.lines and row.startswith("# "):
            d.title = row[2:].strip()
            continue
        m = _TS.match(row)
        if m:
            h, mi, s = map(int, m.groups())
            rest, spk = row[m.end():], None
            sm = _SPK.match(rest)
            if sm:
                spk, rest = sm.group(1), rest[sm.end():]
            d.lines.append(Line(h * 3600 + mi * 60 + s, spk, rest))
        elif row.strip() and d.lines:
            d.lines[-1].text += "\n" + row            # a hand-made continuation line
        elif row.strip():
            d.extra.append(row)
    return d


def clean_name(s: str | None) -> str:
    """Speaker names travel inside **…:** so they cannot hold asterisks, a final colon or line breaks."""
    return re.sub(r"[:\s]+$", "", re.sub(r"\s+", " ", re.sub(r"[*\r\n]+", " ", s or ""))).strip()[:60]


def serialize(d: Doc) -> str:
    out = ["---", *d.front, "---", ""] if d.front else []
    if d.title:
        out += ["# " + d.title, ""]
    out += d.extra
    if d.extra:
        out.append("")
    for ln in d.lines:
        text = re.sub(r"\n(?=\s*\[\d{1,2}:\d{2}:\d{2}\])", " ", re.sub(r"\n{2,}", "\n", ln.text.strip()))
        out.append(f"[{fmt_ts(ln.t)}] " + (f"**{ln.spk}:** " if ln.spk else "") + text)
    return "\n".join(out) + "\n"


# ---------------------------------------------------------------- glossary, speakers, replacing
def _glossary_text(text, pats):
    n = 0
    for pat, rep in pats:
        text, k = _sub(pat, rep, text)
        n += k
    return text, n


def apply_glossary(d: Doc, rows) -> int:
    pats, n = _glossary_patterns(rows), 0
    for ln in d.lines:
        ln.text, k = _glossary_text(ln.text, pats)
        n += k
    return n


def rename_speakers(d: Doc, names: dict[str, str | None]) -> int:
    """All at once, so two names can be swapped safely."""
    n = 0
    for ln in d.lines:
        if ln.spk and ln.spk in names and names[ln.spk] != ln.spk:
            ln.spk = names[ln.spk]
            n += 1
    return n


def finder(find: str, word=False, match_case=False) -> re.Pattern:
    p = re.escape(find)
    return re.compile(rf"(?<!\w){p}(?!\w)" if word else p, 0 if match_case else re.I)


def replace_all(d: Doc, find: str, rep: str, word=False, match_case=False, dry=False) -> int:
    if not find:
        return 0
    pat, n = finder(find, word, match_case), 0
    for ln in d.lines:
        x, k = pat.subn(lambda m: rep if match_case else _keep_case(m.group(0), rep), ln.text)
        n += k
        if not dry:
            ln.text = x
    return n


# ---------------------------------------------------------------- lines and the machine's word times
def _window_end(lines, i):
    return next((x.t for x in lines[i + 1:] if x.t > lines[i].t), math.inf)


def line_words(lines, i, segments) -> list:
    """[[start, end, word, probability], …] spoken during line i."""
    a, b = math.floor(lines[i].t), _window_end(lines, i)
    return [w for s in segments or [] if s["end"] >= a and s["start"] < b
            for w in s.get("words") or [] if a <= w[0] < b]


def doubt_lines(lines, segments) -> set[int]:
    """Numbers of the lines worth a second listen."""
    out: set[int] = set()
    if not segments:
        return out
    for i, ln in enumerate(lines):
        if i and lines[i - 1].t == ln.t:
            if i - 1 in out:
                out.add(i)
            continue
        p = [w[3] for w in line_words(lines, i, segments) if len(w) > 3 and w[3] is not None]
        if p and sum(p) / len(p) < 0.55:
            out.add(i)
            continue
        a, b = math.floor(ln.t), _window_end(lines, i)
        if any(a <= s["start"] < b and ((s.get("avg_logprob") or 0) < -1 or (s.get("no_speech_prob") or 0) > 0.6) for s in segments):
            out.add(i)
    return out


def split_line(d: Doc, i: int, at: int, segments, now: float | None = None) -> bool:
    ln = d.lines[i]
    left, right = ln.text[:at].rstrip(), ln.text[at:].strip()
    if not left.strip() or not right:
        return False
    end, words = _window_end(d.lines, i), line_words(d.lines, i, segments)
    if now is not None and ln.t < now < end:                    # you are listening right there
        t = now
    elif words:
        t = words[min(len(words) - 1, math.floor(len(left.split()) * len(words) / len(ln.text.split()) + 0.5))][0]
    else:
        t = ln.t + (end - ln.t if math.isfinite(end) else max(2, len(ln.text) / 14)) * len(left) / len(ln.text)
    d.lines[i:i + 1] = [replace(ln, text=left), Line(max(ln.t, math.floor(t)), ln.spk, right)]
    return True


def merge_up(d: Doc, i: int) -> int:
    if i < 1:
        return -1
    a, b = d.lines[i - 1], d.lines[i]
    at = len(a.text.rstrip())
    a.text = " ".join(x for x in (a.text.strip(), b.text.strip()) if x)
    a.spk = a.spk or b.spk
    del d.lines[i]
    return at


# ---------------------------------------------------------------- learning from corrections
def _bare(w):
    return re.sub(r"^[\W_]+|[\W_]+$", "", w)


def _changes(a: list[str], b: list[str]):
    """Word by word: the replaced stretches of 1 to 3 words."""
    x, y = [_bare(w).lower() for w in a], [_bare(w).lower() for w in b]
    m, n = len(x), len(y)
    L = [[0] * (n + 1) for _ in range(m + 1)]
    for i in range(m - 1, -1, -1):
        for j in range(n - 1, -1, -1):
            L[i][j] = L[i + 1][j + 1] + 1 if x[i] == y[j] else max(L[i + 1][j], L[i][j + 1])
    out, i, j = [], 0, 0
    while i < m or j < n:
        if i < m and j < n and x[i] == y[j]:
            i, j = i + 1, j + 1
            continue
        i0, j0 = i, j
        while (i < m or j < n) and not (i < m and j < n and x[i] == y[j]):
            if j >= n or (i < m and L[i + 1][j] >= L[i][j + 1]):
                i += 1
            else:
                j += 1
        p, q = [w for w in map(_bare, a[i0:i]) if w], [w for w in map(_bare, b[j0:j]) if w]
        if 0 < len(p) <= 3 and 0 < len(q) <= 3:
            out.append((" ".join(p), " ".join(q)))
    return out


def learned(d: Doc, segments, glossary=(), least=2) -> list[dict]:
    """Changes the person made more than once: worth a glossary entry. Only suggestions."""
    pats, known, seen = _glossary_patterns(glossary), {r[0].lower() for r in glossary}, {}
    for i, ln in enumerate(d.lines):
        if i and d.lines[i - 1].t == ln.t:                        # two lines in one second: too close to tell apart
            continue
        words = [w[2] for w in line_words(d.lines, i, segments)]
        if not words or len(words) > 400:
            continue
        machine, _ = _glossary_text("".join(words).strip(), pats)
        mine = " ".join([ln.text] + [x.text for x in d.lines[i + 1:] if x.t == ln.t])
        for x, y in _changes(machine.split(), mine.split()):
            if len(x) < 3 or x.lower() in known or x.lower() == y.lower():
                continue
            e = seen.setdefault((x.lower(), y.lower()), {"heard": x.lower(), "correct": y, "n": 0})
            e["n"] += 1
            if y[0].islower():                                    # prefer the spelling from the middle of a sentence
                e["correct"] = y
    return sorted((e for e in seen.values() if e["n"] >= least), key=lambda e: -e["n"])[:12]


# ---------------------------------------------------------------- finding speakers again without losing edits
def relabel(d: Doc, segments, turns, voice_at, name) -> None:
    """Give the lines a person already corrected the voices just found. Their words stay as they are.

    A line is cut in two only where its words are still exactly the machine's; an edited line gets the
    voice that speaks most of it. voice_at(turns, seconds) -> voice; name(voice) -> label.
    """
    out = []
    for i, ln in enumerate(d.lines):
        words, mine = line_words(d.lines, i, segments), ln.text.split()
        alone = not (i and d.lines[i - 1].t == ln.t) and not (i + 1 < len(d.lines) and d.lines[i + 1].t == ln.t)
        ks = [voice_at(turns, (w[0] + w[1]) / 2) for w in words]
        if alone and words and "".join(w[2] for w in words).split() == mine and len(words) == len(mine):
            runs = []                                              # [voice, first word, last word]
            for j, k in enumerate(ks):
                if runs and (k is None or k == runs[-1][0]):
                    runs[-1][2] = j
                else:
                    runs.append([k, j, j])
            out += [Line(max(ln.t, math.floor(words[a][0])) if a else ln.t, name(k) if k is not None else ln.spk, " ".join(mine[a:b + 1]))
                    for k, a, b in runs]
            continue
        spoken: dict = {}
        if any(k is not None for k in ks) and alone:
            for w, k in zip(words, ks):
                if k is not None:
                    spoken[k] = spoken.get(k, 0) + w[1] - w[0]
        else:
            a, b = ln.t, min(_window_end(d.lines, i), ln.t + max(2, len(ln.text) / 10))
            for s, e, k in turns:
                if min(b, e) > max(a, s):
                    spoken[k] = spoken.get(k, 0) + min(b, e) - max(a, s)
        out.append(replace(ln, spk=name(max(spoken, key=spoken.get)) if spoken else ln.spk))
    d.lines = out


# ---------------------------------------------------------------- exports
@dataclass
class Para:
    who: str
    t: float
    text: str


def paragraphs(d: Doc, name_of=lambda s: s) -> list[Para]:
    out: list[Para] = []
    for ln in d.lines:
        text = re.sub(r"\s*\n\s*", " ", ln.text.strip())
        if not text:
            continue
        who = name_of(ln.spk) if ln.spk else ""
        if out and out[-1].who == who:
            out[-1].text += " " + text
        else:
            out.append(Para(who, ln.t, text))
    return out


def _join(paras):
    return "\n\n".join((p.who + ": " if p.who else "") + p.text for p in paras)


def to_text(d: Doc) -> str:
    return (d.title + "\n\n" if d.title else "") + _join(paragraphs(d)) + "\n"


# Ways of addressing someone: on their own they do not say who it is, so they may stay in the text.
TITLES = set(("ibu bu bapak pak bpk mama mam papa bapa ama ina kak kakak adik adek ade mas mbak bang abang om tante nenek kakek opa oma "
              "tuan nyonya nona haji hajah pendeta romo pastor suster bruder guru kepala desa dokter dr prof mr mrs ms miss sir the van der den de dan and").split())
_CODE = re.compile(r"^[A-Z]{1,3}\d{1,3}$")


def is_anonymous(s: str) -> bool:
    return bool(re.match(r"^(speaker|person|pembicara|orang) \d+$", s, re.I) or _CODE.match(s))


@dataclass
class Anonymous:
    text: str
    paras: list[Para]
    codes: dict[str, str]
    title: str
    key: str
    check: list[dict]           # words that still look like names, for the person to judge


def anonymous(d: Doc, profiles=(), hide=(), hidden="[…]") -> Anonymous:
    """Codes instead of names. profiles = everyone known in the folder (they may be talked about without speaking)."""
    given = {p["name"]: (p.get("code") or "").strip() for p in reversed(profiles) if p.get("name")}
    speaking = list(dict.fromkeys(ln.spk for ln in d.lines if ln.spk))
    taken = {c for c in given.values() if c} | {s for s in speaking if _CODE.match(s)}
    used: dict[str, str] = {}                                     # one code never stands for two people
    codes: dict[str, str] = {}
    for name in dict.fromkeys(speaking + [p["name"] for p in profiles if p.get("name")]):
        c = given.get(name, "") or (name if _CODE.match(name) else "")
        if not c or c in used:
            c = next(x for x in (f"P{k:02d}" for k in range(1, 10 ** 6)) if x not in taken)
            taken.add(c)
        used[c] = codes[name] = c
    L, R = r"(?<![^\W_])", r"(?![^\W_])"
    rules, parts = [], {}
    for name, code in codes.items():
        if is_anonymous(name):
            continue
        ws = name.split()
        rules.append((re.compile(L + r"\s+".join(map(re.escape, ws)) + R, re.I), code, len(name) + 1000))
        for w in ws:
            if len(w) > 2 and w.lower() not in TITLES and w[0].isupper():
                parts[w] = hidden if parts.get(w, code) != code else code
    rules += [(re.compile(L + re.escape(w.strip()) + R, re.I), hidden, len(w) + 500) for w in hide if w.strip()]
    # a name on its own ("Rambu" for Ibu Rambu), only when written as a name, so ordinary words stay
    rules += [(re.compile(f"{L}(?:{re.escape(w)}|{re.escape(w.upper())}){R}"), code, len(w)) for w, code in parts.items()]
    rules.sort(key=lambda r: -r[2])

    def scrub(text):                                              # marks first, so one replacement is never caught by the next
        marks = []

        def mark(code):
            marks.append(code)
            return f"\ue000{len(marks) - 1}\ue001"
        for pat, code, _ in rules:
            text = pat.sub(lambda _m, c=code: mark(c), text)
        return re.sub(r"\ue000(\d+)\ue001", lambda m: marks[int(m.group(1))], text)

    paras = [replace(p, text=scrub(p.text)) for p in paragraphs(d, codes.get)]
    body = _join(paras)

    def q(s):
        return '"' + s.replace('"', '""') + '"' if re.search(r'[",\n]', s) else s
    key = "code,name\n" + "\n".join(f"{q(c)},{q(n)}" for n, c in codes.items() if n in speaking or c in body) + "\n"
    return Anonymous(body + "\n", paras, codes, scrub(d.title or ""), key, _name_like([p.text for p in paras], set(codes.values())))


_UP = "[" + "".join(chr(c) for c in range(0x41, 0x2000) if chr(c).isupper()) + "]"
_NAME = _UP + r"(?:[^\W\d_]|['’-])+"
_NAMES = re.compile(rf"(?<=[^\W_] ){_NAME}(?: {_NAME})*|(?<=[,;)] ){_NAME}(?: {_NAME})*")


def _name_like(texts, codes):
    n: dict[str, int] = {}
    for m in (m for t in texts for m in _NAMES.finditer(t)):
        ws = [w for w in m.group(0).split(" ") if w not in codes]
        while ws and ws[0].lower() in TITLES:
            ws.pop(0)
        w = " ".join(ws)
        if len(w) > 2 and w.lower() not in TITLES:
            n[w] = n.get(w, 0) + 1
    return [{"word": w, "n": c} for w, c in sorted(n.items(), key=lambda x: -x[1])][:60]


def safe_stem(stem: str, codes: dict[str, str]) -> str:
    """A file name that does not give the person away."""
    low = stem.lower()
    leak = any(len(w) > 2 and w not in TITLES and w in low for n in codes if not is_anonymous(n) for w in n.lower().split())
    return "transcript" if leak else stem


def to_srt(d: Doc, duration: float | None, segments) -> str:
    L, said = d.lines, []
    i = 0
    while i < len(L):                                             # lines of the same second share its words, by length
        k = next((k for k in range(i + 1, len(L)) if L[k].t != L[i].t), len(L))
        words, size = line_words(L, i, segments), [len(x.text.split()) for x in L[i:k]]
        total, seen = sum(size) or 1, 0
        for n in size:
            said.append(words[seen * len(words) // total:(seen + n) * len(words) // total])
            seen += n
        i = k

    def ts(sec):
        ms = math.floor(sec * 1000 + 0.5)
        return f"{fmt_ts(ms / 1000)},{ms % 1000:03d}"
    start = [w[0][0] if w and w[0][0] - x.t < (math.inf if i and L[i - 1].t == x.t else 1.5) else x.t for i, (x, w) in enumerate(zip(L, said))]
    for i in range(1, len(start)):
        if start[i] <= start[i - 1]:
            start[i] = start[i - 1] + 0.4
    out = []
    for i, ln in enumerate(L):
        heard = said[i][-1][1] if said[i] else start[i] + max(1.5, len(ln.text) / 13)
        nxt = start[i + 1] if i + 1 < len(start) else None
        end = min(heard + 0.2, start[i] + 12, nxt if nxt is not None else duration or math.inf)
        if end <= start[i]:
            end = nxt if nxt is not None else start[i] + 1.5
        text = re.sub(r"\n+", " ", ln.text.strip())
        out.append(f"{i + 1}\n{ts(start[i])} --> {ts(end)}\n{ln.spk + ': ' if ln.spk else ''}{text}\n")
    return "\n".join(out)


# ---------------------------------------------------------------- hearing a passage again
def replace_span(d: Doc, a: float, b: float, new: list[Line]) -> None:
    """Put new lines where the lines that start in [a, b) were."""
    keep = [ln for ln in d.lines if not a <= ln.t < b]
    at = sum(1 for ln in keep if ln.t < a)
    d.lines = keep[:at] + new + keep[at:]


def splice_segments(old: list[dict], a: float, b: float, new: list[dict]) -> list[dict]:
    """The machine's own record of the same change, so doubts and word times stay right."""
    out = []
    for s in old or []:
        if s["end"] <= a or s["start"] >= b:
            out.append(s)
            continue
        ws = s.get("words") or []
        for part in ([w for w in ws if w[0] < a], [w for w in ws if w[0] >= b]):    # a segment that reaches over the edge
            if part:
                out.append({**s, "start": part[0][0], "end": part[-1][1], "words": part, "text": "".join(w[2] for w in part).strip()})
    return sorted(out + new, key=lambda s: s["start"])
