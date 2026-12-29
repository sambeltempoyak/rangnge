"""Rangnge engine orders: the work people send to this laptop from the web app.

Flow (network only at steps 1, 2 and 4, and only when the owner presses a button):
  1. Sync: ask Drive for order files marked {rangnge_engine: <this account>, rangnge_state: queued}.
     An order is only a file somebody wrote, so it is checked first: who really owns it, whether the files it
     names are theirs, and whether the owner of this laptop knows them. If not, the owner is asked.
  2. Download each order into  %LOCALAPPDATA%\\Rangnge\\Engine cache\\<user>\\<recording> (<id>)\\
     (audio + the user's project settings), and tell the user "downloaded to the engine".
  3. Transcribe and find speakers locally (no network).
  4. Send back: rewrite the user's transcript and order file in place; mark it done.
     If offline (or on a metered connection and the owner says wait), it stays "ready to send".
     When something went wrong the user is told that too, in plain words.
  5. An hour after sending, the cache folder is deleted (or at once with Clear cache); the files of a failed
     order after a week. The ledger keeps only the history: who, which file, when, how long. No audio, no text.
"""
from __future__ import annotations

import datetime as _dt
import json
import re
import shutil
import socket
import threading
from pathlib import Path

from core import (APP_NAME, AUDIO_EXTS, PROJECT_FILE, SIDECAR_SUFFIX, TRANSCRIPT_SUFFIX, VOICES_FILE, app_data_dir,
                  drop_checkpoints, keep_unreadable, now_iso, read_json, write_json, write_safe)
from gdrive import DriveError, Offline

ENGINE_NAME = socket.gethostname() or "laptop"
STATES = {
    "asks": "waiting for your yes",
    "listed": "not downloaded yet",
    "downloaded": "downloaded, not transcribed yet",
    "transcribing": "being transcribed",
    "transcribed": "transcribed, not sent back yet",
    "sent": "sent back to the user's Drive",
    "cleared": "done · cache deleted (history only)",
    "failed": "needs a look",
    "superseded": "cancelled, or replaced by a newer order",
}
ORDER_OF_STATES = ["asks", "failed", "listed", "downloaded", "transcribing", "transcribed", "sent", "cleared", "superseded"]
OPEN = ("asks", "listed", "downloaded", "failed")            # not being worked on, not finished
NO_ACCESS = "This laptop cannot open the files of this order any more: the person cancelled it, or removed them."


class Refused(Exception):
    """This order cannot be done. The message is written for the person who sent it."""


def cache_root() -> Path:
    p = app_data_dir() / "Engine cache"
    p.mkdir(parents=True, exist_ok=True)
    return p


def _safe(s: str, n: int = 60) -> str:
    s = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", s or "")[:n].strip(" .")
    if re.fullmatch(r"(?i)(con|prn|aux|nul|com\d|lpt\d)(\..*)?", s):      # names Windows keeps for itself
        s = "_" + s
    return s or "untitled"


def _event(what: str, **extra) -> dict:
    return {"at": now_iso(), "what": what, "by": f"Rangnge engine ({ENGINE_NAME})", **extra}


def _dump(d):
    return json.dumps(d, ensure_ascii=False, indent=1)


class OrderBook:
    """engine-orders.json: one entry per order, kept after the files are deleted, and who may send orders."""

    def __init__(self, path: Path | None = None):
        self.path = path or (app_data_dir() / "engine-orders.json")
        self.lock = threading.RLock()      # a download and a transcription may finish in the same instant
        d = read_json(self.path)
        if not isinstance(d, dict):
            keep_unreadable(self.path)
            d = {}
        self.orders: dict[str, dict] = d.get("orders", {})
        self.known: dict[str, str] = d.get("known", {})        # email -> since when
        if "known" not in d:                                   # people served before 2.1 are known already
            self.known = {e: now_iso() for o in self.orders.values() if o.get("state") in ("sent", "cleared")
                          and (e := (o.get("user") or {}).get("email", "").lower())}

    def save(self):
        with self.lock:
            write_safe(self.path, _dump({"app": APP_NAME, "kind": "engine order history", "updated": now_iso(),
                                         "known": self.known, "orders": self.orders}))

    def get(self, oid):
        return self.orders.get(oid)

    def by_state(self, *states):
        return [o for o in list(self.orders.values()) if o["state"] in states]

    def set(self, o: dict, state: str | None = None, **fields):
        with self.lock:
            if state:
                o["state"] = state
                o.setdefault("times", {})[state] = now_iso()
                if state != "failed":
                    o.pop("message", None)
                    o.pop("tell", None)
            o.update(fields)
            self.save()

    def fail(self, o: dict, message: str, tell: str = ""):
        """`message` is for the owner of this laptop, `tell` for the person waiting (sent at the next chance)."""
        self.set(o, "failed", message=message, tell=tell or "The engine could not finish this recording. You can send it again.")

    def recover(self) -> int:
        """After a crash or a power cut nothing is being transcribed any more, whatever the book says."""
        stuck = self.by_state("transcribing")
        for o in stuck:
            self.set(o, "downloaded" if local_audio(o).exists() else "listed")
        return len(stuck)


# ---------------------------------------------------------------- 1. sync
def _who(f: dict) -> dict:
    """The Google account behind a file: its owner, or in a shared drive (no owners) whoever wrote it last."""
    p = (f.get("owners") or [None])[0] or f.get("lastModifyingUser") or {}
    return {"name": p.get("displayName") or "", "email": (p.get("emailAddress") or "").lower()}


def _same_hands(a: dict, b: dict) -> bool:
    if a.get("driveId") or b.get("driveId"):
        return a.get("driveId") == b.get("driveId")
    return bool(_who(a)["email"]) and _who(a)["email"] == _who(b)["email"]


def _read_order(drive, book: OrderBook, f: dict) -> dict:
    """One order file, checked, as an entry for the book."""
    try:
        sc = json.loads(drive.read_text(f["id"]))
        od = sc["order"]
        od["audio"]["id"], od["transcript_id"]
    except (ValueError, KeyError, TypeError) as e:
        raise Refused("The order file is damaged. Please send the recording again.") from e
    who = _who(f)
    by = od.get("by") if isinstance(od.get("by"), dict) else {}
    if by.get("name") and (by.get("email") or "").lower() == who["email"]:
        who["name"] = str(by["name"])
    audio, why = od["audio"], []
    if not f.get("name", "").endswith(SIDECAR_SUFFIX):
        raise Refused("This is not a Rangnge order file.")
    files = {}
    for key, fid in (("audio", audio["id"]), ("transcript", od["transcript_id"]), ("project", od.get("project_id")), ("voices", od.get("voices_id"))):
        if not fid:
            continue
        try:
            files[key] = m = drive.meta(fid)
        except DriveError as e:
            if not e.no_access:
                raise
            if key in ("audio", "transcript"):
                raise Refused(f"The engine could not open the {'recording' if key == 'audio' else 'transcript'}. Please send the order again.") from e
            continue
        if m.get("trashed") and key in ("audio", "transcript"):
            raise Refused("The recording or its transcript is in the trash.")
        if not _same_hands(f, m):                             # someone could name a file that is not theirs to give
            why.append(f"“{m.get('name', '')}” belongs to {_who(m)['email'] or 'someone else'}")
    # whatever the order says, only a transcript is ever written to, and only sound is ever transcribed
    if not files["transcript"].get("name", "").endswith(TRANSCRIPT_SUFFIX) or files["transcript"].get("mimeType", "").startswith("application/vnd.google-apps"):
        raise Refused("The order points to a file that is not a transcript.")
    a = files["audio"]
    if Path(a.get("name", "")).suffix.lower() not in AUDIO_EXTS and not re.match(r"(audio|video)/", a.get("mimeType", "")):
        raise Refused("The order points to a file that is not a recording.")
    if who["email"] != drive.email.lower() and who["email"] not in book.known:
        why.insert(0, f"{who['email'] or 'someone without an address'} has not sent you an order before")
    n = str(od.get("speakers", "auto"))
    return {
        "id": str(od.get("id") or f["id"]), "sidecar_id": f["id"], "audio_id": a["id"], "transcript_id": files["transcript"]["id"],
        "project_id": od["project_id"] if files.get("project", {}).get("name") == PROJECT_FILE else None,
        "voices_id": od["voices_id"] if files.get("voices", {}).get("name") == VOICES_FILE else None,
        "user": who, "file": a.get("name") or audio.get("name") or "", "size": int(a.get("size") or 0),
        "duration": od.get("duration"), "description": str(od.get("description") or ""), "recorded": str(od.get("recorded") or ""),
        "language": str(od.get("language") or "id"), "speakers": n if re.fullmatch(r"[1-9]|1\d|20|none", n) else "auto",
        "mode": "speakers" if od.get("mode") == "speakers" else "full",
        "folder": str(od.get("folder") or ""), "history": sc.get("history") or [], "why": why, "state": "asks" if why else "listed",
        "times": {"listed": now_iso()},
    }


def sync(drive, book: OrderBook, log=print) -> list[dict]:
    """Find new orders for this engine. Returns the entries added. One bad order never stops the others."""
    new = []
    tell_failures(drive, book, log)
    for f in drive.find_orders("queued"):
        known = next((o for o in book.orders.values() if o["sidecar_id"] == f["id"] and o["state"] in ("downloaded", "transcribing", "transcribed")), None)
        try:
            entry = _read_order(drive, book, f)
        except Refused as e:
            who = _who(f)
            entry = {"id": f["id"], "sidecar_id": f["id"], "user": who, "file": f.get("name", "").removesuffix(SIDECAR_SUFFIX), "history": [], "times": {}}
            with book.lock:
                book.orders[f["id"]] = entry
            book.fail(entry, str(e), tell=str(e))
            log(f"Refused {f.get('name')}: {e}")
            _tell(drive, book, entry, check_id=False)
            continue
        except Offline:
            raise
        except Exception as e:  # noqa: BLE001
            log(f"Could not read order {f.get('name')}: {e}")
            continue
        old = book.get(entry["id"])
        if old and old["state"] != "failed":
            if known and known is old:                         # downloaded earlier, but the note to the user did not arrive
                _note_downloaded(drive, book, old, log)
            continue
        for o in book.orders.values():
            if o["sidecar_id"] == f["id"] and o["id"] != entry["id"] and o["state"] in OPEN:
                book.set(o, "superseded", message="The person sent a newer order for this recording.")
        with book.lock:
            book.orders[entry["id"]] = entry
        new.append(entry)
        log(f"New order: {entry['file']} from {entry['user']['name'] or entry['user']['email']}")
    book.save()
    return new


def accept(book: OrderBook, o: dict):
    """The owner of this laptop says yes: to this order, and from now on to this person."""
    if o["user"].get("email"):
        book.known.setdefault(o["user"]["email"].lower(), now_iso())
    book.set(o, "listed", why=[])
    for x in book.by_state("asks"):                            # the same person's other orders need no second yes
        if x["user"]["email"] == o["user"]["email"] and len(x["why"]) == 1 and "before" in x["why"][0]:
            book.set(x, "listed", why=[])


def decline(book: OrderBook, o: dict):
    book.fail(o, "You said no to this order.", tell="The owner of this engine did not take this order.")


# ---------------------------------------------------------------- 2. download
def order_dir(o: dict) -> Path:
    who = _safe(o["user"].get("name") or o["user"].get("email", "").split("@")[0] or "someone")
    return cache_root() / who / f"{_safe(Path(o['file']).stem)} ({re.sub(r'[^A-Za-z0-9]', '', o['id'])[:6]})"


def local_audio(o: dict) -> Path:
    ext = Path(o["file"]).suffix.lower()
    return order_dir(o) / (_safe(Path(o["file"]).stem) + (ext if ext in AUDIO_EXTS else ".audio"))


def _still_wanted(drive, o: dict) -> bool:
    p = drive.meta(o["sidecar_id"]).get("properties") or {}
    return p.get("rangnge_engine") == drive.email and p.get("rangnge_state") != "cancelled"


def _note_downloaded(drive, book, o, log):
    try:
        sc = drive.read_json(o["sidecar_id"])
        if (sc.get("order") or {}).get("id") != o["id"]:
            return
        sc["history"] = [*(sc.get("history") or []), _event("downloaded to the engine")]
        sc["status"] = {"state": "downloaded", "engine": ENGINE_NAME, "updated": now_iso()}
        drive.update_text(o["sidecar_id"], _dump(sc), "application/json")
        drive.set_properties(o["sidecar_id"], {"rangnge_state": "downloaded"})
        book.set(o, None, history=sc["history"])
    except (Offline, DriveError) as e:                         # the recording is here; the note can wait for the next Sync
        log(f"  (could not tell them yet: {e})")


def download(drive, book: OrderBook, o: dict, on_progress=None, is_cancelled=lambda: False, log=print) -> Path | None:
    """Fetch one order. None when it was cancelled meanwhile."""
    try:
        if not _still_wanted(drive, o):
            book.set(o, "superseded", message=NO_ACCESS)
            return None
        d = order_dir(o)
        d.mkdir(parents=True, exist_ok=True)
        book.set(o, None, cache=str(d))
        audio = local_audio(o)
        drive.download(o["audio_id"], audio, on_progress, is_cancelled)
        sc = drive.read_json(o["sidecar_id"])
        write_json(audio.with_name(audio.stem + SIDECAR_SUFFIX), sc)     # the transcriber adds its results to this copy
        if o["mode"] == "speakers":
            text = drive.read_text(o["transcript_id"])
            write_safe(audio.with_name(audio.stem + TRANSCRIPT_SUFFIX), text)
            write_safe(audio.with_name(audio.stem + ".as sent.md"), text)
    except DriveError as e:
        if not e.no_access:
            raise
        clear(book, o)
        book.set(o, "superseded", message=NO_ACCESS)
        return None
    for fid, name in ((o.get("project_id"), PROJECT_FILE), (o.get("voices_id"), VOICES_FILE)):
        if fid:
            try:
                write_safe(d / name, drive.read_text(fid))
            except Exception as e:  # noqa: BLE001
                log(f"  (could not fetch {name}: {e})")
    book.set(o, "downloaded")
    _note_downloaded(drive, book, o, log)
    return audio


# ---------------------------------------------------------------- 3. after transcription
def mark_transcribed(book: OrderBook, o: dict):
    sc = read_json(local_audio(o).with_name(local_audio(o).stem + SIDECAR_SUFFIX), {}) or {}
    res = sc.get("result") or {}
    meta = res.get("meta") or {}
    book.set(o, "transcribed", duration=meta.get("duration") or o.get("duration"),
             voices=sorted((res.get("voices") or {}).keys()))


# ---------------------------------------------------------------- 4. send back
def send_back(drive, book: OrderBook, o: dict, log=print) -> bool:
    audio = local_audio(o)
    result = (read_json(audio.with_name(audio.stem + SIDECAR_SUFFIX), {}) or {}).get("result") or {}
    md_file = audio.with_name(audio.stem + TRANSCRIPT_SUFFIX)
    if not md_file.exists() or not result:
        book.fail(o, "The transcript is missing from the cache. Fetch the order again.")
        return False
    text = md_file.read_text(encoding="utf-8")
    try:
        meta = drive.meta(o["sidecar_id"])
        state = (meta.get("properties") or {}).get("rangnge_state")
        remote = drive.read_json(o["sidecar_id"])
        if state == "cancelled" or (remote.get("order") or {}).get("id", o["id"]) != o["id"]:
            book.set(o, "superseded", message="The person cancelled this order or sent a newer one; this result was not sent.")
            return False
        if state == "done" and (remote.get("status") or {}).get("state") == "done":     # sent before, only the book missed it
            book.set(o, "sent")
            return True
        if o["mode"] == "speakers":                            # their words may have changed since: name the voices in the newest text
            now = drive.read_text(o["transcript_id"])
            sent = audio.with_name(audio.stem + ".as sent.md")
            if sent.exists() and now != sent.read_text(encoding="utf-8"):
                from speakers import relabel_markdown
                text = relabel_markdown(now, result)
        hist = [*(remote.get("history") or []), _event("transcribed", at_local=o.get("times", {}).get("transcribed")),
                _event("sent back to the user's Drive")]
        remote.update(history=hist, result=result, status={"state": "done", "progress": 1.0, "engine": ENGINE_NAME, "updated": now_iso()})
        drive.update_text(o["transcript_id"], text, "text/markdown")
        drive.update_text(o["sidecar_id"], _dump(remote), "application/json")
        # last of all: the web app reads "done" here, and then ends this account's access
        drive.set_properties(o["sidecar_id"], {"rangnge_state": "done", "rangnge_empty": "0"})
    except DriveError as e:
        if not e.no_access:
            raise
        book.set(o, "superseded", message=NO_ACCESS)
        return False
    book.set(o, "sent", history=hist)
    log(f"Sent back {o['file']} to {o['user'].get('name') or o['user'].get('email')}.")
    return True


def send_all(drive, book: OrderBook, log=print) -> tuple[int, list[str]]:
    """Everything that is ready. Returns (how many were sent, what did not work)."""
    sent, trouble = 0, []
    for o in book.by_state("transcribed"):
        try:
            sent += send_back(drive, book, o, log)
        except Offline:
            raise
        except Exception as e:  # noqa: BLE001
            trouble.append(f"{o['file']}: {e}")
    tell_failures(drive, book, log)
    return sent, trouble


def _tell(drive, book, o, check_id=True):
    try:
        try:
            sc = drive.read_json(o["sidecar_id"])
        except ValueError:                                     # not readable as an order: only the flag can be set
            sc = None
        if check_id and isinstance(sc, dict) and (sc.get("order") or {}).get("id") != o["id"]:
            return book.set(o, None, tell="")
        if isinstance(sc, dict):
            sc["status"] = {"state": "failed", "message": o["tell"], "engine": ENGINE_NAME, "updated": now_iso()}
            sc["history"] = [*(sc.get("history") or []), _event("the engine could not finish", note=o["tell"])]
            drive.update_text(o["sidecar_id"], _dump(sc), "application/json")
        drive.set_properties(o["sidecar_id"], {"rangnge_state": "failed"})
        book.set(o, None, tell="", told=now_iso())
    except DriveError as e:
        if e.no_access:
            book.set(o, None, tell="")                         # nobody left to tell


def tell_failures(drive, book: OrderBook, log=print) -> int:
    waiting = [o for o in book.by_state("failed") if o.get("tell")]
    for o in waiting:
        _tell(drive, book, o)
    return len(waiting)


# ---------------------------------------------------------------- 5. clean up
def clear(book: OrderBook, o: dict) -> bool:
    d = Path(o.get("cache") or order_dir(o))
    if cache_root() in d.parents and d.exists():
        drop_checkpoints(d)
        shutil.rmtree(d, ignore_errors=True)
        if d.exists():                                         # a file is still open somewhere: try again later, never pretend
            return False
        try:   # remove the user's folder too when it is empty
            if d.parent != cache_root() and not any(d.parent.iterdir()):
                d.parent.rmdir()
        except OSError:
            pass
    if o["state"] in ("sent", "superseded"):
        msg = o.get("message")
        book.set(o, "cleared", **({"message": msg} if msg else {}))
    else:
        book.set(o, None, cache_deleted=now_iso())
    return True


def auto_clear(book: OrderBook, hours: float = 1.0, failed_days: float = 7.0) -> int:
    n = 0
    now = _dt.datetime.now().astimezone()
    drop_checkpoints(older_than_days=30)
    for o in book.by_state("sent", "superseded", "failed"):
        if o["state"] == "failed" and not (o.get("cache") and Path(o["cache"]).exists()):
            continue
        try:
            ts = _dt.datetime.fromisoformat((o.get("times") or {}).get(o["state"]))
        except (TypeError, ValueError):
            continue
        if (now - ts).total_seconds() > (failed_days * 24 if o["state"] == "failed" else hours) * 3600:
            n += clear(book, o)
    return n


def cache_size() -> int:
    return sum(f.stat().st_size for f in cache_root().rglob("*") if f.is_file())
