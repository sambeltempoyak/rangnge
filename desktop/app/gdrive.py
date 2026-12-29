"""Rangnge engine's own connection to Google Drive.

Used only by the engine owner, on the engine account of their choice.
- Sign-in: the standard "installed app" flow. A browser opens, the owner says yes, Google sends a
  code back to a tiny one-time web server on 127.0.0.1, and the code is exchanged for a key.
- The long-lived key (refresh token) is kept in Windows Credential Manager, never in a file.
- Permission: full Drive ("see, edit… all your Google Drive files"). Needed because orders are files
  other people created and shared; the narrow drive.file permission cannot see those.
- The engine never creates files in anyone's Drive. It only downloads, and rewrites the contents of
  files the user's web app made, so nothing counts against the engine account's storage.
- Network is used only when the owner presses Sync or Send back.
"""
from __future__ import annotations

import base64
import hashlib
import http.client
import http.server
import json
import os
import secrets
import shutil
import socket
import subprocess
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from pathlib import Path
from typing import Callable

SCOPES = "https://www.googleapis.com/auth/drive openid email"
API = "https://www.googleapis.com/drive/v3"
UPLOAD = "https://www.googleapis.com/upload/drive/v3"
SERVICE = "Rangnge"
KEY_NAME = "google-engine"


class NotConnected(Exception):
    pass


class Offline(Exception):
    pass


class DriveError(RuntimeError):
    """Google answered, but with a no. `code` is the HTTP status."""

    def __init__(self, code: int, detail: str = ""):
        super().__init__(f"Drive said {code}: {detail}")
        self.code = code

    @property
    def no_access(self) -> bool:                  # deleted, or not shared with this account (any more)
        return self.code in (403, 404)


NET = (urllib.error.URLError, http.client.HTTPException, OSError)      # everything a bad connection can throw


# ---------------------------------------------------------------- network state
def online(timeout: float = 3.0) -> bool:
    try:
        with socket.create_connection(("www.googleapis.com", 443), timeout=timeout):
            return True
    except OSError:
        return False


def metered() -> bool | None:
    """True on a metered connection (phone hotspot, mobile data), False if not, None if unknown."""
    if os.name != "nt":
        return None
    ps = ("[void][Windows.Networking.Connectivity.NetworkInformation,Windows,ContentType=WindowsRuntime];"
          "$p=[Windows.Networking.Connectivity.NetworkInformation]::GetInternetConnectionProfile();"
          "if($p){$c=$p.GetConnectionCost();Write-Output $c.NetworkCostType}")
    try:
        out = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True,
                             timeout=8, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout.strip()
    except Exception:
        return None
    if not out:
        return None
    return out in ("Fixed", "Variable")


# ---------------------------------------------------------------- key storage
def _kr():
    import keyring
    return keyring


def load_refresh() -> dict:
    try:
        raw = _kr().get_password(SERVICE, KEY_NAME)
        return json.loads(raw) if raw else {}
    except Exception:
        return {}


def save_refresh(d: dict | None):
    try:
        if d:
            _kr().set_password(SERVICE, KEY_NAME, json.dumps(d))
        else:
            _kr().delete_password(SERVICE, KEY_NAME)
    except Exception:
        pass


# ---------------------------------------------------------------- sign-in
class _Catch(http.server.BaseHTTPRequestHandler):
    result: dict = {}

    def do_GET(self):  # noqa: N802
        q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
        if "state" not in q:                          # a browser asking for an icon, for instance
            self.send_response(404)
            self.end_headers()
            return
        _Catch.result = {k: v[0] for k, v in q.items()}
        ok = "code" in _Catch.result
        body = ("<html><body style='font-family:sans-serif;background:#F5F3EA;color:#342C2A;padding:40px'>"
                f"<h2 style='color:#465A0C'>{'Rangnge engine is connected.' if ok else 'Sign-in was not completed.'}</h2>"
                "<p>You can close this tab and go back to Rangnge.</p></body></html>").encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


def _post(url, data: dict) -> dict:
    req = urllib.request.Request(url, data=urllib.parse.urlencode(data).encode(),
                                 headers={"Content-Type": "application/x-www-form-urlencoded"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"Google said {e.code}: {e.read().decode('utf-8', 'replace')[:300]}") from e


def sign_in(client_id: str, client_secret: str, timeout_s: int = 300) -> dict:
    """Open the browser for consent; returns {email, refresh_token, …} and stores it."""
    srv = http.server.HTTPServer(("127.0.0.1", 0), _Catch)
    port = srv.server_address[1]
    redirect = f"http://127.0.0.1:{port}"
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    state = secrets.token_urlsafe(16)
    url = "https://accounts.google.com/o/oauth2/v2/auth?" + urllib.parse.urlencode({
        "client_id": client_id, "redirect_uri": redirect, "response_type": "code", "scope": SCOPES,
        "code_challenge": challenge, "code_challenge_method": "S256", "access_type": "offline",
        "prompt": "consent", "state": state})
    _Catch.result = {}
    srv.timeout = 1
    webbrowser.open(url)
    t0 = time.time()
    while not _Catch.result and time.time() - t0 < timeout_s:
        srv.handle_request()
    srv.server_close()
    res = _Catch.result
    if not secrets.compare_digest(res.get("state", ""), state) or "code" not in res:
        raise RuntimeError(res.get("error") or "sign-in was cancelled or timed out")
    tok = _post("https://oauth2.googleapis.com/token", {
        "code": res["code"], "client_id": client_id, "client_secret": client_secret,
        "redirect_uri": redirect, "grant_type": "authorization_code", "code_verifier": verifier})
    if "refresh_token" not in tok:
        raise RuntimeError("Google did not hand over a lasting key; try again")
    info = _get_json("https://openidconnect.googleapis.com/v1/userinfo", tok["access_token"])
    rec = {"client_id": client_id, "client_secret": client_secret, "refresh_token": tok["refresh_token"],
           "email": info.get("email", ""), "connected": time.strftime("%Y-%m-%d %H:%M")}
    save_refresh(rec)
    return rec


def _get_json(url, token):
    req = urllib.request.Request(url, headers={"Authorization": f"Bearer {token}"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode())


# ---------------------------------------------------------------- Drive
class Drive:
    """The handful of Drive calls the engine needs."""

    def __init__(self, rec: dict | None = None):
        self.rec = rec or load_refresh()
        if not self.rec.get("refresh_token"):
            raise NotConnected()
        self.email = self.rec.get("email", "")
        self._tok, self._exp = "", 0.0

    def token(self) -> str:
        if time.time() > self._exp:
            try:
                t = _post("https://oauth2.googleapis.com/token", {
                    "client_id": self.rec["client_id"], "client_secret": self.rec["client_secret"],
                    "refresh_token": self.rec["refresh_token"], "grant_type": "refresh_token"})
            except RuntimeError as e:
                if "invalid_grant" in str(e):
                    raise NotConnected("The engine's Google sign-in expired; connect again.") from e
                raise
            except NET as e:
                raise Offline() from e
            self._tok, self._exp = t["access_token"], time.time() + t.get("expires_in", 3600) - 120
        return self._tok

    def _req(self, method, url, data=None, headers=None, raw=False, tries=4):
        url += ("&" if "?" in url else "?") + "supportsAllDrives=true"
        for i in range(1, tries + 1):
            req = urllib.request.Request(url, data=data, method=method,
                                         headers={"Authorization": f"Bearer {self.token()}", **(headers or {})})
            try:
                r = urllib.request.urlopen(req, timeout=120)
                if raw:
                    return r
                with r:
                    body = r.read()
                return json.loads(body.decode()) if body else {}
            except urllib.error.HTTPError as e:
                detail = e.read().decode("utf-8", "replace")[:300]
                busy = e.code in (429, 500, 502, 503, 504) or (e.code == 403 and "ateLimitExceeded" in detail)
                if e.code == 401:
                    self._exp = 0                 # the hour-long key ran out early: ask for a new one
                elif not busy:
                    raise DriveError(e.code, detail) from e
                if i == tries:
                    raise DriveError(e.code, detail) from e
            except NET as e:
                if i == tries:
                    raise Offline() from e
            time.sleep(self.pause * 2 ** (i - 1) + secrets.randbelow(100) / 1000 * self.pause)

    pause = 1.0                                   # seconds before the second try, then 2, then 4

    def find_orders(self, state: str = "queued") -> list[dict]:
        q = (f"properties has {{ key='rangnge_engine' and value='{self.email}' }} and "
             f"properties has {{ key='rangnge_state' and value='{state}' }} and trashed = false")
        out, page = [], ""
        while True:
            url = (f"{API}/files?q={urllib.parse.quote(q)}&corpora=allDrives&includeItemsFromAllDrives=true"
                   "&fields=nextPageToken,files(id,name,modifiedTime,owners(displayName,emailAddress),driveId,lastModifyingUser(displayName,emailAddress),properties)"
                   + (f"&pageToken={page}" if page else ""))
            r = self._req("GET", url)
            out += r.get("files", [])
            page = r.get("nextPageToken")
            if not page:
                return out

    def meta(self, fid: str) -> dict:
        return self._req("GET", f"{API}/files/{fid}?fields=id,name,size,md5Checksum,mimeType,trashed,driveId,owners(displayName,emailAddress),properties")

    def read_text(self, fid: str) -> str:
        for i in range(3):
            try:
                with self._req("GET", f"{API}/files/{fid}?alt=media", raw=True) as r:
                    return r.read().decode("utf-8")
            except (http.client.HTTPException, OSError) as e:      # cut off in the middle
                if i == 2:
                    raise Offline() from e

    def read_json(self, fid: str) -> dict:
        return json.loads(self.read_text(fid))

    def download(self, fid: str, dest: Path, on_progress: Callable[[float], None] | None = None,
                 is_cancelled: Callable[[], bool] = lambda: False) -> int:
        """Fetch a file whole. A cut connection is picked up where it stopped, and the result is checked."""
        m = self.meta(fid)
        size, md5 = int(m.get("size") or 0), m.get("md5Checksum")
        tmp = dest.with_name(dest.name + ".part")
        dest.parent.mkdir(parents=True, exist_ok=True)
        free = shutil.disk_usage(dest.parent).free
        if size and free < size + (1 << 28):
            raise RuntimeError(f"not enough room on this laptop: the recording needs {size >> 20} MB, {free >> 20} MB is free")
        tmp.unlink(missing_ok=True)
        done, stuck, h = 0, 0, hashlib.md5(usedforsecurity=False)
        with open(tmp, "wb") as fh:
            while True:
                before = done
                try:
                    with self._req("GET", f"{API}/files/{fid}?alt=media", raw=True, headers={"Range": f"bytes={done}-"} if done else {}) as r:
                        if done and r.status != 206:          # the server starts over, so do we
                            fh.seek(0)
                            fh.truncate()
                            done, h = 0, hashlib.md5(usedforsecurity=False)
                        while b := r.read(1 << 18):
                            if is_cancelled():
                                raise InterruptedError()
                            fh.write(b)
                            h.update(b)
                            done += len(b)
                            if on_progress and size:
                                on_progress(min(1.0, done / size))
                except InterruptedError:
                    raise
                except NET:
                    pass
                if done >= size:
                    break
                stuck = 0 if done > before else stuck + 1
                if stuck >= 3:
                    raise Offline()
                time.sleep(self.pause * (1 + stuck))
        if (size and done != size) or (md5 and h.hexdigest() != md5):
            tmp.unlink(missing_ok=True)
            raise RuntimeError("the recording did not arrive whole; press Sync to fetch it again")
        os.replace(tmp, dest)
        return done

    def update_text(self, fid: str, text: str, mime: str = "text/plain"):
        return self._req("PATCH", f"{UPLOAD}/files/{fid}?uploadType=media&fields=id",
                         data=text.encode("utf-8"), headers={"Content-Type": f"{mime}; charset=UTF-8"})

    def set_properties(self, fid: str, props: dict):
        return self._req("PATCH", f"{API}/files/{fid}?fields=id",
                         data=json.dumps({"properties": props}).encode(), headers={"Content-Type": "application/json"})
