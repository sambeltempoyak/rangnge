"""Rangnge engine orders: the work people send to this laptop from the web app.

Flow (network only at steps 1, 2 and 4, and only when the owner presses a button):
  1. Sync: ask Drive for order files marked {rangnge_engine: <this account>, rangnge_state: queued}.
  2. Download each order into  %LOCALAPPDATA%\\Rangnge\\Engine cache\\<user>\\<recording> (<id>)\\
     (audio + the user's project settings), and tell the user "downloaded to the engine".
  3. Transcribe and find speakers locally (no network).
  4. Send back: rewrite the user's transcript and order file in place; mark it done.
     If offline (or on a metered connection and the owner says wait), it stays "ready to send".
  5. An hour after sending, the cache folder is deleted (or at once with Clear cache).
     The ledger keeps only the history: who, which file, when, how long, flags. No audio, no text.
"""
from __future__ import annotations

import datetime as _dt
import re
import shutil
import socket
from pathlib import Path

from core import APP_NAME, app_data_dir, now_iso, read_json, write_json

ENGINE_NAME = socket.gethostname() or "laptop"
STATES = {
    "listed": "not downloaded yet",
    "downloaded": "downloaded, not transcribed yet",
    "transcribing": "being transcribed",
    "transcribed": "transcribed, not sent back yet",
    "sent": "sent back to the user's Drive",
    "cleared": "done · cache deleted (history only)",
    "failed": "needs a look",
    "superseded": "replaced by a newer order",
}
ORDER_OF_STATES = ["failed", "listed", "downloaded", "transcribing", "transcribed", "sent", "cleared", "superseded"]


def cache_root() -> Path:
    p = app_data_dir() / "Engine cache"
    p.mkdir(parents=True, exist_ok=True)
    return p


def _safe(s: str, n: int = 60) -> str:
    s = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", s or "").strip(" .")
    return (s or "untitled")[:n]


def _event(what: str, **extra) -> dict:
    return {"at": now_iso(), "what": what, "by": f"Rangnge engine ({ENGINE_NAME})", **extra}


class OrderBook:
    """engine-orders.json: one entry per order, kept after the files are deleted."""

    def __init__(self, path: Path | None = None):
        self.path = path or (app_data_dir() / "engine-orders.json")
        d = read_json(self.path, {}) or {}
        self.orders: dict[str, dict] = d.get("orders", {})

    def save(self):
        write_json(self.path, {"app": APP_NAME, "kind": "engine order history", "updated": now_iso(),
                               "orders": self.orders})

    def get(self, oid):
        return self.orders.get(oid)

    def by_state(self, *states):
        return [o for o in self.orders.values() if o["state"] in states]

    def set(self, o: dict, state: str | None = None, **fields):
        if state:
            o["state"] = state
            o.setdefault("times", {})[state] = now_iso()
        o.update(fields)
        self.save()


# ---------------------------------------------------------------- 1. sync
def sync(drive, book: OrderBook, log=print) -> list[dict]:
    """Find new orders for this engine. Returns the entries added."""
    new = []
    for f in drive.find_orders("queued"):
        try:
            sc = drive.read_json(f["id"])
        except Exception as e:
            log(f"Could not read order {f.get('name')}: {e}")
            continue
        od = sc.get("order") or {}
        oid = od.get("id") or f["id"]
        if oid in book.orders and book.orders[oid]["state"] not in ("failed",):
            continue
        owner = (f.get("owners") or [{}])[0]
        by = od.get("by") or {}
        if isinstance(by, str):
            by = {"email": by}
        audio = od.get("audio") or {}
        entry = {
            "id": oid, "sidecar_id": f["id"], "audio_id": audio.get("id"), "transcript_id": od.get("transcript_id"),
            "project_id": od.get("project_id"), "voices_id": od.get("voices_id"),
            "user": {"name": by.get("name") or owner.get("displayName") or "", "email": by.get("email") or owner.get("emailAddress", "")},
            "file": audio.get("name") or sc.get("source", ""), "size": int(audio.get("size") or 0),
            "duration": od.get("duration"), "description": od.get("description", ""), "recorded": od.get("recorded", ""),
            "language": od.get("language", "id"), "speakers": od.get("speakers", "auto"), "mode": od.get("mode", "full"),
            "folder": od.get("folder", ""), "history": sc.get("history", []), "state": "listed",
            "times": {"listed": now_iso()},
        }
        book.orders[oid] = entry
        new.append(entry)
        log(f"New order: {entry['file']} from {entry['user']['name'] or entry['user']['email']}")
    book.save()
    return new


# ---------------------------------------------------------------- 2. download
def order_dir(o: dict) -> Path:
    who = _safe(o["user"].get("name") or o["user"].get("email", "").split("@")[0] or "someone")
    stem = _safe(Path(o["file"]).stem)
    return cache_root() / who / f"{stem} ({o['id'][:6]})"


def local_audio(o: dict) -> Path:
    return order_dir(o) / (_safe(Path(o["file"]).stem) + (Path(o["file"]).suffix or ".audio"))


def download(drive, book: OrderBook, o: dict, on_progress=None, is_cancelled=lambda: False, log=print):
    d = order_dir(o)
    d.mkdir(parents=True, exist_ok=True)
    audio = local_audio(o)
    drive.download(o["audio_id"], audio, on_progress, is_cancelled)
    for fid, name in ((o.get("project_id"), "rangnge-project.json"), (o.get("voices_id"), "rangnge-voices.json")):
        if fid:
            try:
                (d / name).write_text(drive.read_text(fid), encoding="utf-8")
            except Exception as e:
                log(f"  (could not fetch {name}: {e})")
    sc = drive.read_json(o["sidecar_id"])
    # local copy of the order file: the transcriber adds its results to it
    write_json(audio.with_name(audio.stem + ".rangnge.json"), sc)
    if o["mode"] == "speakers" and o.get("transcript_id"):
        (audio.with_name(audio.stem + ".transcript.md")).write_text(drive.read_text(o["transcript_id"]), encoding="utf-8")
    # tell the user
    sc.setdefault("history", []).append(_event("downloaded to the engine"))
    sc["status"] = {"state": "downloaded", "engine": ENGINE_NAME, "updated": now_iso()}
    drive.update_text(o["sidecar_id"], _dump(sc), "application/json")
    drive.set_properties(o["sidecar_id"], {"rangnge_state": "downloaded"})
    book.set(o, "downloaded", cache=str(d), history=sc["history"])
    return audio


def _dump(d):
    import json
    return json.dumps(d, ensure_ascii=False, indent=1)


# ---------------------------------------------------------------- 3. after transcription
def mark_transcribed(book: OrderBook, o: dict):
    sc = read_json(local_audio(o).with_name(local_audio(o).stem + ".rangnge.json"), {}) or {}
    res = sc.get("result") or {}
    meta = res.get("meta") or {}
    book.set(o, "transcribed", duration=meta.get("duration") or o.get("duration"),
             voices=sorted((res.get("voices") or {}).keys()))


# ---------------------------------------------------------------- 4. send back
def send_back(drive, book: OrderBook, o: dict, log=print) -> bool:
    audio = local_audio(o)
    local_sc = read_json(audio.with_name(audio.stem + ".rangnge.json"), {}) or {}
    md_file = audio.with_name(audio.stem + ".transcript.md")
    if not md_file.exists():
        raise RuntimeError("the transcript is missing from the cache")
    remote = drive.read_json(o["sidecar_id"])
    if (remote.get("order") or {}).get("id", o["id"]) != o["id"]:
        book.set(o, "superseded", message="The user sent a newer order for this recording; this result was not sent.")
        return False
    hist = remote.setdefault("history", [])
    hist.append(_event("transcribed", at_local=o.get("times", {}).get("transcribed")))
    hist.append(_event("sent back to the user's Drive"))
    remote["result"] = local_sc.get("result") or {}
    remote["status"] = {"state": "done", "progress": 1.0, "engine": ENGINE_NAME, "updated": now_iso()}
    drive.update_text(o["transcript_id"], md_file.read_text(encoding="utf-8"), "text/markdown")
    drive.update_text(o["sidecar_id"], _dump(remote), "application/json")
    drive.set_properties(o["sidecar_id"], {"rangnge_state": "done"})
    book.set(o, "sent", history=hist)
    log(f"Sent back {o['file']} to {o['user'].get('name') or o['user'].get('email')}.")
    return True


# ---------------------------------------------------------------- 5. clean up
def clear(book: OrderBook, o: dict):
    d = Path(o.get("cache") or order_dir(o))
    if d.exists():
        shutil.rmtree(d, ignore_errors=True)
    try:   # remove the user's folder too when it is empty
        if d.parent != cache_root() and not any(d.parent.iterdir()):
            d.parent.rmdir()
    except Exception:
        pass
    if o["state"] in ("sent", "superseded"):
        book.set(o, "cleared")
    else:
        book.set(o, None, cache_deleted=now_iso())


def auto_clear(book: OrderBook, hours: float = 1.0) -> int:
    n = 0
    now = _dt.datetime.now().astimezone()
    for o in book.by_state("sent", "superseded"):
        t = (o.get("times") or {}).get(o["state"])
        try:
            ts = _dt.datetime.fromisoformat(t)
        except Exception:
            continue
        if (now - ts).total_seconds() > hours * 3600:
            clear(book, o)
            n += 1
    return n


def cache_size() -> int:
    return sum(f.stat().st_size for f in cache_root().rglob("*") if f.is_file())
