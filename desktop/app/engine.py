"""Engine mode: this computer transcribes for other people through shared Google Drive folders.

How it works (no server, no API, no cost):
  1. Someone (e.g. Berta) uploads a recording in the Rangnge web app and presses
     "Send to Ejak's laptop". The web app creates, next to the audio:
        <name>.rangnge.json      {"request": {...}, "status": {"state": "queued"}}
        <name>.transcript.md     a placeholder that says "status: queued"
  2. Her project folder is shared with the engine owner, who adds it to My Drive.
     Google Drive for desktop makes it an ordinary folder on this laptop.
  3. When the owner presses "Check shared folders now" (nothing runs in the background),
     Rangnge looks in those folders. For each queued request it transcribes,
     finds the speakers and rewrites both files *in place*, updating the status as it goes.
  4. Drive syncs the files back; the web app sees "done" and shows the transcript.

See docs/ENGINE-PROTOCOL.md for the exact file format.
"""
from __future__ import annotations

import datetime as _dt
import os
import socket
from pathlib import Path

from core import (AUDIO_EXTS, has_transcript, now_iso, read_json, sidecar_path, transcript_path,
                  write_json)

STALE_HOURS = 3
ENGINE_NAME = os.environ.get("COMPUTERNAME") or socket.gethostname() or "laptop"


def _age_hours(iso: str) -> float:
    try:
        t = _dt.datetime.fromisoformat(iso)
        if t.tzinfo is None:
            t = t.astimezone()
        return (_dt.datetime.now().astimezone() - t).total_seconds() / 3600
    except Exception:
        return 1e9


def wants_engine(audio: Path, auto_all: bool = False) -> dict | None:
    """Return the request if this recording is waiting for an engine, else None."""
    sc = read_json(sidecar_path(audio))
    if isinstance(sc, dict) and sc.get("request"):
        req = sc["request"]
        if req.get("engine", "laptop") not in ("laptop", "engine", "any"):
            return None
        st = sc.get("status") or {}
        state = st.get("state", "queued")
        if state == "queued":
            return req
        if state == "working" and _age_hours(st.get("updated", "")) > STALE_HOURS:
            return req                       # an engine stopped half-way: pick it up again
        return None
    if auto_all and not has_transcript(audio):
        return {"engine": "laptop", "by": "", "language": "", "speakers": "auto", "auto": True}
    return None


def scan(folders: list[str], auto_all: bool = False, limit: int = 50) -> list[tuple[Path, dict]]:
    jobs = []
    for f in folders:
        root = Path(f)
        if not root.is_dir():
            continue
        for dirpath, dirs, files in os.walk(root):
            dirs[:] = [d for d in dirs if not d.startswith(".")]
            for name in files:
                p = Path(dirpath) / name
                if p.suffix.lower() in AUDIO_EXTS:
                    try:
                        req = wants_engine(p, auto_all)
                    except Exception:
                        req = None
                    if req is not None:
                        jobs.append((p, req))
                        if len(jobs) >= limit:
                            return jobs
    return jobs


def set_status(audio: Path, state: str, progress: float | None = None, message: str = "") -> None:
    """Update the request file in place (only when it exists or the job came from the engine)."""
    sc_file = sidecar_path(audio)
    sc = read_json(sc_file, {}) or {}
    st = sc.get("status") or {}
    st.update({"state": state, "engine": ENGINE_NAME, "updated": now_iso()})
    if progress is not None:
        st["progress"] = round(progress, 3)
    if message:
        st["message"] = message
    elif "message" in st and state in ("working", "done"):
        st.pop("message")
    sc["status"] = st
    sc.setdefault("app", "Rangnge")
    sc.setdefault("source", audio.name)
    write_json(sc_file, sc)


def placeholder_waiting(audio: Path) -> bool:
    tp = transcript_path(audio)
    return tp.exists() and not has_transcript(audio)
