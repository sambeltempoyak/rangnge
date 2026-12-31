"""Rangnge core: file conventions, project settings, glossary and the speech engines.

Nothing in here touches the GUI, so it can be tested on its own.

File conventions (shared with the web app, see docs/ENGINE-PROTOCOL.md):
  <recording>.mp3                 the audio
  <recording>.transcript.md       the transcript people read and edit
  <recording>.rangnge.json        machine data: raw Whisper output, word times, confidence,
                                  detected voices, engine request/status
  rangnge-project.json            project settings: glossary, vocabulary, speaker profiles
  rangnge-voices.json             voice library (opt-in; voiceprints are biometric data)
  .rangnge/                       local-only extras: backups

Files that may live in a Google Drive folder are always rewritten *in place* (never
write-to-temp-then-rename), so Google Drive keeps the same file and the web app,
which may only see files it created itself, can still read the new content.
"""
from __future__ import annotations

import csv
import datetime as _dt
import hashlib
import json
import os
import re
import shutil
import threading
import time
from pathlib import Path
from typing import Callable, Iterable

APP_NAME = "Rangnge"
APP_VERSION = "2.1"
OLD_APP_NAME = "Transkrip"

AUDIO_EXTS = {
    ".mp3", ".wav", ".m4a", ".aac", ".ogg", ".opus", ".flac", ".wma",
    ".mp4", ".m4v", ".mov", ".webm", ".3gp", ".amr", ".mkv",
}
TRANSCRIPT_SUFFIX = ".transcript.md"
SIDECAR_SUFFIX = ".rangnge.json"
PROJECT_FILE = "rangnge-project.json"
VOICES_FILE = "rangnge-voices.json"
LOCAL_DIR = ".rangnge"           # hidden, local-only (backups)
OLD_VAULT_DIR = ".transkrip"     # Transkrip 1.x settings, migrated once
TS_RE = re.compile(r"^\s*\[(\d{1,2}):(\d{2}):(\d{2})\]\s?")
SPEAKER_RE = re.compile(r"\*\*([^*\n]{1,60}?):\*\*\s?")   # "**Pak Umbu:** " after the timestamp

# (label shown in the app, faster-whisper model name)
MODEL_CHOICES = [
    ("Turbo - accurate and fast (recommended)", "large-v3-turbo"),
    ("Large v3 - most accurate, slowest", "large-v3"),
    ("Medium - balanced", "medium"),
    ("Small - quick rough draft", "small"),
]
OV_REPOS = {
    "large-v3-turbo": "OpenVINO/whisper-large-v3-turbo-int8-ov",
    "large-v3": "OpenVINO/whisper-large-v3-int8-ov",
    "medium": "OpenVINO/whisper-medium-int8-ov",
    "small": "OpenVINO/whisper-small-int8-ov",
}
DEVICE_CHOICES = [
    ("Processor (CPU) - most reliable", "cpu"),
    ("Intel Arc graphics - faster (experimental)", "GPU"),
    ("Intel AI Boost NPU - low power (experimental)", "NPU"),
]
LANG_CHOICES = [
    ("Bahasa Indonesia", "id"),
    ("Javanese / Basa Jawa", "jw"),
    ("Sundanese / Basa Sunda", "su"),
    ("Malay / Bahasa Melayu", "ms"),
    ("English", "en"),
    ("Auto-detect", "auto"),
]
PROMPTS = {
    "id": "Berikut ini transkrip wawancara dalam bahasa Indonesia.",
    "jw": "Punika transkrip wawancara.",
    "su": "Ieu transkrip wawancara.",
    "ms": "Berikut ialah transkrip temu bual.",
    "en": "The following is an interview transcript.",
}
# Speaker colours: Sokola palette first, then soft companions (all readable as chips)
SPEAKER_COLOURS = ["#465A0C", "#DB8806", "#785E44", "#475B28", "#49546D", "#B3D56E",
                   "#DFB044", "#8A6D9E", "#5E8C8A", "#A0522D"]
SR = 16000


# ---------------------------------------------------------------- paths
def app_data_dir() -> Path:
    base = os.environ.get("LOCALAPPDATA") or str(Path.home() / ".local" / "share")
    p = Path(base) / APP_NAME
    p.mkdir(parents=True, exist_ok=True)
    return p


def models_dir() -> Path:
    p = app_data_dir() / "models"
    p.mkdir(parents=True, exist_ok=True)
    return p


def migrate_old_models(log: Callable[[str], None] = print) -> int:
    """Move speech models downloaded by Transkrip 1.x, so nothing is downloaded twice."""
    base = os.environ.get("LOCALAPPDATA") or str(Path.home() / ".local" / "share")
    old = Path(base) / OLD_APP_NAME / "models"
    if not old.is_dir():
        return 0
    moved = 0
    for sub in ("cpu", "openvino"):
        src = old / sub
        if not src.is_dir():
            continue
        for m in src.iterdir():
            dst = models_dir() / sub / m.name
            if m.is_dir() and not dst.exists():
                dst.parent.mkdir(parents=True, exist_ok=True)
                try:
                    shutil.move(str(m), str(dst))
                    moved += 1
                    log(f"Reused the '{m.name}' model from Transkrip (no new download needed).")
                except Exception as e:
                    log(f"Could not reuse old model {m.name}: {e}")
    return moved


def is_audio(path: Path) -> bool:
    return path.is_file() and path.suffix.lower() in AUDIO_EXTS


def transcript_path(audio: Path) -> Path:
    return audio.with_name(audio.stem + TRANSCRIPT_SUFFIX)


def sidecar_path(audio: Path) -> Path:
    return audio.with_name(audio.stem + SIDECAR_SUFFIX)


def has_transcript(audio: Path) -> bool:
    """A transcript exists and is not just the web app's 'waiting for the engine' placeholder."""
    tp = transcript_path(audio)
    if not tp.exists():
        return False
    try:
        with open(tp, encoding="utf-8") as fh:
            head = fh.read(600)
    except Exception:
        return True
    return "status: queued" not in head and "status: working" not in head and "status: downloaded" not in head


def list_audio(folder: Path, only_new: bool = False) -> list[Path]:
    out = []
    for root, dirs, files in os.walk(folder):
        dirs[:] = sorted(d for d in dirs if not d.startswith("."))
        for f in sorted(files):
            p = Path(root) / f
            if p.suffix.lower() in AUDIO_EXTS and not (only_new and has_transcript(p)):
                out.append(p)
    return out


def write_in_place(path: Path, text: str) -> None:
    """Rewrite a file keeping its identity (Google Drive keeps the same file id)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)


def write_safe(path: Path, text: str) -> None:
    """For files that live only on this laptop: the old version stays whole until the new one is complete."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.{threading.get_ident()}.new")       # two threads never share one half-written file
    with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)
        fh.flush()
        os.fsync(fh.fileno())
    for wait in (0.05, 0.2, 0.5, None):          # Windows: an antivirus may hold the old file for a moment
        try:
            os.replace(tmp, path)
            return
        except PermissionError:
            if wait is None:
                raise
            time.sleep(wait)


def read_json(path: Path, default=None):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def keep_unreadable(path: Path) -> Path | None:
    """A settings file that cannot be read is set aside, never written over."""
    if not path.exists() or path.stat().st_size == 0:
        return None
    dest = path.with_name(f"{path.stem} (unreadable {_dt.datetime.now():%Y-%m-%d %H%M%S}){path.suffix}")
    shutil.copy2(path, dest)
    return dest


def write_json(path: Path, data) -> None:
    write_in_place(path, json.dumps(data, ensure_ascii=False, indent=1))


# ---------------------------------------------------------------- checkpoints
# Long recordings survive a stop or a crash. A checkpoint holds words people said, so it is
# deleted together with the recording's other cached files.
def checkpoint_dir() -> Path:
    p = app_data_dir() / "checkpoints"
    p.mkdir(exist_ok=True)
    return p


def checkpoint_file(audio: Path, opts: dict) -> Path:
    st = audio.stat()                            # a different recording under the same name starts afresh
    key = f"{audio}|{st.st_size}|{int(st.st_mtime)}|{opts.get('engine')}|{opts.get('model')}|{opts.get('model_dir')}|{opts.get('language')}"
    return checkpoint_dir() / (hashlib.sha1(key.encode()).hexdigest()[:16] + ".json")


def drop_checkpoints(inside: Path | None = None, older_than_days: float | None = None) -> int:
    n = 0
    for f in checkpoint_dir().glob("*.json"):
        audio = (read_json(f, {}) or {}).get("audio", "")
        gone = inside is not None and audio and Path(inside) in Path(audio).parents
        old = older_than_days is not None and time.time() - f.stat().st_mtime > older_than_days * 86400
        if gone or old:
            f.unlink(missing_ok=True)
            n += 1
    return n


# ---------------------------------------------------------------- time
def fmt_ts(sec: float) -> str:
    sec = max(0, int(sec))
    return f"{sec // 3600:02d}:{sec % 3600 // 60:02d}:{sec % 60:02d}"


def parse_ts(line: str) -> float | None:
    m = TS_RE.match(line)
    if not m:
        return None
    h, mnt, s = (int(x) for x in m.groups())
    return h * 3600 + mnt * 60 + s


def now_iso() -> str:
    return _dt.datetime.now().astimezone().isoformat(timespec="seconds")


# ---------------------------------------------------------------- project settings
class Project:
    """A recordings folder and its rangnge-project.json.

    Keeps the same method names as Transkrip's Vault, so the window code stays simple.
    """

    def __init__(self, root: Path):
        self.root = Path(root)
        self.dir = self.root / LOCAL_DIR
        self.file = self.root / PROJECT_FILE
        self.data = self._load()

    # -- storage ---------------------------------------------------------
    def _blank(self) -> dict:
        return {"app": APP_NAME, "version": 1, "glossary": [], "vocabulary": [], "speakers": [],
                "settings": {"voice_library": False, "auto_assign_voices": False}}

    def _load(self) -> dict:
        d = read_json(self.file)
        if isinstance(d, dict):
            base = self._blank()
            base.update(d)
            base["settings"] = {**self._blank()["settings"], **(d.get("settings") or {})}
            return base
        keep_unreadable(self.file)
        d = self._blank()
        old = self.root / OLD_VAULT_DIR
        if old.is_dir():                         # one-time migration from Transkrip 1.x
            d["glossary"] = [[a, b] for a, b in _read_old_glossary(old / "glossary.csv")]
            d["vocabulary"] = _read_lines(old / "vocabulary.txt")
            d["speakers"] = [{"name": n} for n in _read_lines(old / "speakers.txt")]
            d["migrated_from"] = "Transkrip 1.x (.transkrip folder kept as it was)"
        return d

    def reload(self):
        self.data = self._load()

    def _change(self, key: str, value) -> None:
        """Change one thing on top of the newest version: the web app may have changed the others."""
        if self.file.exists():
            self.data = self._load()
        self.data[key] = value
        self.save()

    def save(self) -> None:
        self.data["updated"] = now_iso()
        write_json(self.file, self.data)

    def ensure(self) -> None:
        self.dir.mkdir(exist_ok=True)
        try:  # hide the local folder in Explorer, like .obsidian
            import ctypes
            ctypes.windll.kernel32.SetFileAttributesW(str(self.dir), 0x02)
        except Exception:
            pass
        if not self.file.exists():
            self.save()

    @property
    def settings(self) -> dict:
        return self.data["settings"]

    def set_setting(self, key, value):
        if self.file.exists():
            self.data = self._load()
        self._change("settings", {**self.settings, key: value})

    # -- glossary ----------------------------------------------------------
    def load_glossary(self) -> list[tuple[str, str]]:
        return [(r[0], r[1]) for r in self.data.get("glossary", []) if len(r) >= 2 and r[0]]

    def save_glossary(self, rows: Iterable[tuple[str, str]]) -> None:
        self._change("glossary", [[a.strip(), b.strip()] for a, b in rows if a.strip()])

    # -- vocabulary --------------------------------------------------------
    def load_vocab(self) -> list[str]:
        return [v for v in self.data.get("vocabulary", []) if v]

    def save_vocab(self, items: Iterable[str]) -> None:
        self._change("vocabulary", [i.strip() for i in items if i.strip()])

    # -- speakers ----------------------------------------------------------
    def profiles(self) -> list[dict]:
        out = []
        for i, p in enumerate(self.data.get("speakers", [])):
            if not p.get("name"):
                continue
            out.append({"name": p["name"], "colour": p.get("colour") or SPEAKER_COLOURS[i % len(SPEAKER_COLOURS)],
                        "role": p.get("role", ""), "code": p.get("code", ""), "notes": p.get("notes", "")})
        return out

    def save_profiles(self, profiles: list[dict]) -> None:
        self._change("speakers", [p for p in profiles if p.get("name", "").strip()])

    def load_speakers(self) -> list[str]:
        return [p["name"] for p in self.profiles()]

    def add_speaker(self, name: str) -> None:
        if self.file.exists():
            self.data = self._load()
        if name and name not in self.load_speakers():
            profs = self.profiles()
            profs.append({"name": name, "colour": SPEAKER_COLOURS[len(profs) % len(SPEAKER_COLOURS)]})
            self.save_profiles(profs)

    def colour_for(self, name: str) -> str:
        for p in self.profiles():
            if p["name"] == name:
                return p["colour"]
        m = re.match(r"Speaker (\d+)$", name or "")
        if m:
            return SPEAKER_COLOURS[(int(m.group(1)) - 1) % len(SPEAKER_COLOURS)]
        return SPEAKER_COLOURS[sum(map(ord, name or "")) % len(SPEAKER_COLOURS)]

    # -- backups -------------------------------------------------------------
    def backup(self, file: Path) -> Path | None:
        if not file.exists():
            return None
        self.ensure()
        bdir = self.dir / "backups"
        bdir.mkdir(exist_ok=True)
        stamp = _dt.datetime.now().strftime("%Y%m%d-%H%M%S")
        dest = bdir / f"{file.stem} ({stamp}){file.suffix}"
        shutil.copy2(file, dest)
        return dest


Vault = Project      # old name, kept for the window code


def find_project_root(audio: Path, stop: Path | None = None) -> Path:
    """Nearest folder above the audio that holds rangnge-project.json (else the audio's folder)."""
    p = audio.parent
    while True:
        if (p / PROJECT_FILE).exists() or (p / OLD_VAULT_DIR).is_dir():
            return p
        if stop is not None and p == stop or p.parent == p:
            break
        p = p.parent
    return stop if stop is not None else audio.parent


def _read_old_glossary(f: Path):
    if not f.exists():
        return []
    rows = []
    with open(f, encoding="utf-8-sig", newline="") as fh:
        for r in csv.reader(fh):
            if len(r) >= 2 and r[0].strip() and r[0].strip().lower() != "heard":
                rows.append((r[0].strip(), r[1].strip()))
    return rows


def _read_lines(f: Path) -> list[str]:
    if not f.exists():
        return []
    return [l.strip() for l in f.read_text(encoding="utf-8").splitlines() if l.strip()]


# ---------------------------------------------------------------- glossary
def _glossary_patterns(rows):
    pats = []
    for heard, correct in sorted(rows, key=lambda r: -len(r[0])):
        if not heard or heard == correct:
            continue
        before, after = r"(?<!\w)", r"(?!\w)"
        i = correct.lower().find(heard.lower())
        if i >= 0:  # e.g. "uma" -> "uma (rumah)": don't re-apply to text already corrected
            pre, suf = correct[:i], correct[i + len(heard):]
            if pre:
                before += r"(?<!" + re.escape(pre) + ")"
            if suf:
                after += r"(?!" + re.escape(suf) + ")"
        pats.append((re.compile(before + re.escape(heard) + after, re.IGNORECASE), correct))
    return pats


def _keep_case(found: str, rep: str) -> str:
    if rep and found[:1].isupper() and rep[:1].islower():
        return rep[0].upper() + rep[1:]
    return rep


def _sub(pat, rep, text):
    changed = 0

    def fn(m):
        nonlocal changed
        new = _keep_case(m.group(0), rep)
        changed += new != m.group(0)
        return new

    return pat.sub(fn, text), changed


def apply_glossary_line(text: str, rows) -> tuple[str, int]:
    n = 0
    for pat, rep in _glossary_patterns(rows):
        text, k = _sub(pat, rep, text)
        n += k
    return text, n


def apply_glossary(markdown: str, rows) -> tuple[str, int]:
    """Apply corrections to transcript lines only (not front matter, not timestamps)."""
    if not rows:
        return markdown, 0
    pats = _glossary_patterns(rows)
    lines = markdown.split("\n")
    total = 0
    in_front = bool(lines) and lines[0].strip() == "---"
    for i, line in enumerate(lines):
        if in_front:
            if i > 0 and line.strip() == "---":
                in_front = False
            continue
        if line.startswith("#"):
            continue
        cut = line_prefix_end(line)
        head, body = line[:cut], line[cut:]
        for pat, rep in pats:
            body, k = _sub(pat, rep, body)
            total += k
        lines[i] = head + body
    return "\n".join(lines), total


def line_prefix_end(line: str) -> int:
    """Index where the spoken text starts (after "[00:01:02] " and an optional "**Name:** ")."""
    m = TS_RE.match(line)
    if not m:
        return 0
    end = m.end()
    sm = SPEAKER_RE.match(line, end)
    return sm.end() if sm else end


def line_speaker(line: str) -> str | None:
    m = TS_RE.match(line)
    if not m:
        return None
    sm = SPEAKER_RE.match(line, m.end())
    return sm.group(1) if sm else None


def set_line_speaker(line: str, name: str | None) -> str:
    """Put (or remove, if name is None) a speaker label on a transcript line."""
    m = TS_RE.match(line)
    if not m:
        return line
    ts = line[: m.end()].rstrip() + " "
    rest = line[m.end():]
    sm = SPEAKER_RE.match(rest)
    if sm:
        rest = rest[sm.end():]
    return ts + (f"**{name}:** " if name else "") + rest.lstrip()


def rename_speakers(markdown: str, names: dict[str, str | None]) -> tuple[str, int]:
    """Rename speaker labels in a transcript, all at once, so two names can be swapped safely."""
    out, n = [], 0
    for line in markdown.split("\n"):
        who = line_speaker(line)
        if who in names and names[who] != who:
            line, n = set_line_speaker(line, names[who]), n + 1
        out.append(line)
    return "\n".join(out), n


def rename_speaker(markdown: str, old: str, new: str) -> tuple[str, int]:
    return rename_speakers(markdown, {old: new})


def threads_for(percent: int) -> int:
    n = os.cpu_count() or 4
    return max(1, min(n, round(n * percent / 100)))


# ---------------------------------------------------------------- markdown
def build_markdown(audio: Path, lines: list[tuple[float, str | None, str]], meta: dict) -> str:
    """lines = (start seconds, speaker label or None, text)."""
    now = _dt.datetime.now().strftime("%Y-%m-%d %H:%M")
    front = [
        "---",
        f'source: "{audio.name}"',
        f"transcribed: {now}",
        f"model: {meta.get('model', '')}",
        f"engine: {meta.get('engine', '')}",
        f"device: {meta.get('device', '')}",
        f"language: {meta.get('language', '')}",
        f"duration: {fmt_ts(meta.get('duration', 0))}",
        f"speakers: {meta.get('speakers', '')}",
        "status: draft",
        "tags: [transcript]",
        "---",
        "",
        f"# {audio.stem}",
        "",
    ]
    body = []
    for s, spk, t in lines:
        t = t.strip()
        if t:
            body.append(f"[{fmt_ts(s)}] " + (f"**{spk}:** " if spk else "") + t)
    return "\n".join(front + body) + "\n"


def doubtful(seg: dict) -> bool:
    """Whisper was unsure about this passage: worth a second listen."""
    words = seg.get("words") or []
    if words:
        probs = [w[3] for w in words if len(w) > 3]
        if probs and sum(probs) / len(probs) < 0.55:
            return True
    return seg.get("avg_logprob", 0) < -1.0 or seg.get("no_speech_prob", 0) > 0.6


# ---------------------------------------------------------------- engines
class Cancelled(Exception):
    pass


class ModelDownloadError(Exception):
    pass


NETWORK_HELP = (
    "Couldn't download the speech model - the connection was cut (tried 5 times).\n\n"
    "Try one of these:\n"
    "  - Press Try again (it resumes where it stopped).\n"
    "  - Switch network, e.g. your phone's hotspot, or turn off any VPN.\n"
    "  - Pause your antivirus web protection for a few minutes.\n"
    "  - Download the model in your browser and choose \"Use model folder...\".\n\n"
    "The model downloads only once; after that Rangnge works offline."
)
CPU_REPOS = {
    "large-v3-turbo": "mobiuslabsgmbh/faster-whisper-large-v3-turbo",
    "large-v3": "Systran/faster-whisper-large-v3",
    "medium": "Systran/faster-whisper-medium",
    "small": "Systran/faster-whisper-small",
}
MODEL_FILES = ["config.json", "model.bin", "preprocessor_config.json", "tokenizer.json", "vocabulary.*"]     # .json for the large models, .txt for small and medium


def valid_model_dir(folder) -> Path | None:
    """Return the folder (or a sub-folder one level down) that holds a usable CPU model."""
    if not folder:
        return None
    p = Path(folder)
    for cand in [p] + ([c for c in sorted(p.iterdir()) if c.is_dir()] if p.is_dir() else []):
        if (cand / "model.bin").is_file() and (cand / "config.json").is_file() and list(cand.glob("vocabulary.*")):
            return cand
    return None


def with_retries(fn, what, log, is_cancelled, attempts=5):
    waits = [3, 6, 12, 20]
    for i in range(1, attempts + 1):
        if is_cancelled():
            raise Cancelled()
        try:
            log(f"Downloading {what} (attempt {i} of {attempts}; resumes where it stopped)...")
            return fn()
        except Cancelled:
            raise
        except Exception as e:
            log(f"  download interrupted: {type(e).__name__}: {str(e).splitlines()[0][:200]}")
            if i == attempts:
                raise ModelDownloadError(NETWORK_HELP) from e
            for _ in range(waits[i - 1] * 10):
                if is_cancelled():
                    raise Cancelled()
                time.sleep(0.1)


_with_retries = with_retries


def fetch_cpu_model(model, log, is_cancelled) -> str:
    target = models_dir() / "cpu" / model
    if valid_model_dir(target) == target:
        return str(target)                 # already downloaded: no internet needed

    def go():
        from huggingface_hub import snapshot_download
        return snapshot_download(repo_id=CPU_REPOS[model], local_dir=str(target),
                                 allow_patterns=MODEL_FILES)

    with_retries(go, f"model '{model}' (Turbo is about 1.6 GB, first time only)", log, is_cancelled)
    return str(target)


def decode(audio: Path):
    """Whole recording as 16 kHz mono float32 (about 230 MB per hour of audio)."""
    from faster_whisper.audio import decode_audio
    return decode_audio(str(audio), sampling_rate=SR)


ProgressFn = Callable[[float, str, float], None]   # fraction (-1 = busy), latest line, audio seconds done
# A segment is a dict: start, end, text, avg_logprob, no_speech_prob,
# words = [[start, end, word, probability], ...]


def _vocab_prompt(lang, vocab):
    prompt = PROMPTS.get(lang, "")
    if vocab:
        prompt = (prompt + " Istilah: " + ", ".join(vocab) + ".").strip()
    return prompt


class Transcriber:
    """Keeps the loaded model in memory between files."""

    def __init__(self, log: Callable[[str], None] = print):
        self.log = log
        self._cpu = None
        self._cpu_key = None
        self._ov = None
        self._ov_key = None

    def run(self, samples, model: str, device: str, lang: str, vocab: list[str],
            on_progress: ProgressFn, is_cancelled: Callable[[], bool], model_dir: str = "",
            cpu_percent: int = 80, resume: list[dict] | None = None,
            on_checkpoint: Callable[[list[dict]], None] | None = None):
        custom = valid_model_dir(model_dir)
        if device in ("GPU", "NPU") and not custom:
            try:
                return self._run_openvino(samples, model, device, lang, vocab, on_progress, is_cancelled)
            except Cancelled:
                raise
            except Exception as e:  # anything goes wrong -> fall back to the reliable path
                self.log(f"Intel {device} engine could not run ({type(e).__name__}: {e}). Using the CPU instead.")
        return self._run_cpu(samples, model, lang, vocab, on_progress, is_cancelled, custom,
                             threads_for(cpu_percent), resume or [], on_checkpoint)

    # -- CPU: faster-whisper / CTranslate2 --------------------------------
    def _run_cpu(self, samples, model, lang, vocab, on_progress, is_cancelled, custom, threads,
                 resume, on_checkpoint):
        from faster_whisper import WhisperModel

        key = (str(custom) if custom else model, threads)
        if self._cpu_key != key:
            on_progress(-1, "", 0)
            if custom:
                path = str(custom)
                self.log(f"Using model folder {custom}")
            else:
                path = fetch_cpu_model(model, self.log, is_cancelled)
            self.log(f"Loading model into memory (using {threads} of {os.cpu_count()} processor cores)...")
            self._cpu = WhisperModel(path, device="cpu", compute_type="int8", cpu_threads=threads)
            self._cpu_key = key
            self.log("Model ready.")
        if custom:
            model = f"custom ({custom.name})"
        if is_cancelled():
            raise Cancelled()
        duration = len(samples) / SR or 1.0
        out = list(resume)
        offset = out[-1]["end"] if out else 0.0
        out = [x for x in out if x["text"]]          # an empty last entry only marks "heard to the end"
        if offset:
            self.log(f"Resuming from {fmt_ts(offset)} (the earlier part was saved).")
        meta = {"model": model, "device": "cpu", "engine": "this computer", "language": lang, "duration": duration}
        if out and duration - offset < 1.0:          # only the speakers were still to be found
            return out, meta
        language = None if lang == "auto" else lang
        segments, info = self._cpu.transcribe(
            samples[int(offset * SR):],
            language=language,
            task="transcribe",
            beam_size=5,
            vad_filter=True,
            vad_parameters={"min_silence_duration_ms": 500},
            initial_prompt=_vocab_prompt(lang, vocab) or None,
            hotwords=", ".join(vocab) if vocab else None,
            condition_on_previous_text=False,   # avoids runaway repetition on long recordings
            word_timestamps=True,
        )
        last_ck = time.time()
        for s in segments:
            if is_cancelled():
                if on_checkpoint and out:
                    on_checkpoint(out)
                raise Cancelled()
            seg = {"start": round(offset + s.start, 2), "end": round(offset + s.end, 2), "text": s.text.strip(),
                   "avg_logprob": round(s.avg_logprob, 3), "no_speech_prob": round(s.no_speech_prob, 3),
                   "words": [[round(offset + w.start, 2), round(offset + w.end, 2), w.word, round(w.probability, 3)]
                             for w in (s.words or [])]}
            out.append(seg)
            on_progress(min(1.0, seg["end"] / duration), f"[{fmt_ts(seg['start'])}] {seg['text']}", seg["end"])
            if on_checkpoint and time.time() - last_ck > 60:
                on_checkpoint(out)
                last_ck = time.time()
        if on_checkpoint and out:                    # finding the speakers comes next: a stop there loses nothing
            on_checkpoint(out + [{"start": duration, "end": duration, "text": "", "words": []}] if out[-1]["end"] < duration else out)
        return out, {**meta, "language": info.language if language is None else lang}

    # -- Intel GPU / NPU: OpenVINO GenAI ----------------------------------
    def _run_openvino(self, samples, model, device, lang, vocab, on_progress, is_cancelled):
        import openvino_genai as ov_genai

        repo = OV_REPOS[model]
        local = models_dir() / "openvino" / repo.split("/")[-1]
        if not (local / "openvino_encoder_model.xml").exists():
            on_progress(-1, "", 0)
            from huggingface_hub import snapshot_download
            with_retries(lambda: snapshot_download(repo_id=repo, local_dir=str(local)),
                         f"Intel-optimised model {repo}", self.log, is_cancelled, attempts=3)
        if self._ov_key != (model, device):
            on_progress(-1, "", 0)
            self.log(f"Preparing model on Intel {device} (can take a minute the first time)...")
            self._ov = ov_genai.WhisperPipeline(str(local), device)
            self._ov_key = (model, device)
            self.log("Model ready.")

        duration = len(samples) / SR
        chunks = speech_chunks(samples, SR)
        base = {"task": "transcribe", "return_timestamps": True}
        if lang != "auto":
            base["language"] = f"<|{lang}|>"
        extra = {}
        if vocab:
            extra = {"initial_prompt": _vocab_prompt(lang, vocab), "hotwords": ", ".join(vocab)}
        out = []
        for a, b in chunks:
            if is_cancelled():
                raise Cancelled()
            piece = samples[a:b].tolist()
            try:
                res = self._ov.generate(piece, **base, **extra)
            except Exception:
                if not extra:
                    raise
                extra = {}               # older OpenVINO without prompt support
                res = self._ov.generate(piece, **base)
            off = a / SR
            chunks_out = getattr(res, "chunks", None)
            items = ([(off + c.start_ts, off + max(c.end_ts, c.start_ts), c.text.strip()) for c in chunks_out]
                     if chunks_out else
                     [(off, b / SR, str(res.texts[0] if hasattr(res, "texts") else res).strip())])
            for s, e, t in items:
                if t:
                    out.append({"start": round(s, 2), "end": round(e, 2), "text": t, "words": []})
                    on_progress(min(1.0, b / SR / duration), f"[{fmt_ts(s)}] {t}", b / SR)
        return out, {"model": model, "device": f"intel-{device.lower()}", "engine": "this computer",
                     "language": lang, "duration": duration}


def speech_chunks(samples, sr: int = SR, max_len_s: float = 28.0) -> list[tuple[int, int]]:
    """Cut audio at pauses into pieces under max_len_s, dropping silence."""
    from faster_whisper.vad import VadOptions, get_speech_timestamps

    opts = VadOptions(min_silence_duration_ms=500, speech_pad_ms=200, max_speech_duration_s=min(max_len_s, 28.0))
    regions = get_speech_timestamps(samples, opts, sampling_rate=sr)
    limit = int(max_len_s * sr)
    chunks: list[tuple[int, int]] = []
    for r in regions:
        s, e = int(r["start"]), int(r["end"])
        if chunks and e - chunks[-1][0] <= limit:
            chunks[-1] = (chunks[-1][0], e)
        else:
            while e - s > limit:          # safety: hard split very long speech
                chunks.append((s, s + limit))
                s += limit
            chunks.append((s, e))
    return chunks
