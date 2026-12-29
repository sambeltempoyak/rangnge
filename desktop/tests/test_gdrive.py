"""The Drive connection against a small, badly behaved server on this machine."""
import hashlib
import http.server
import json
import sys
import threading
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
import gdrive  # noqa: E402

BODY = bytes(range(256)) * 8000


@pytest.fixture
def google(monkeypatch):
    s = {"cut": 0, "busy": 0, "expired": 0, "log": [], "md5": hashlib.md5(BODY).hexdigest(), "ranges": True}

    class H(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):  # noqa: N802
            s["log"].append(self.headers.get("Range") or self.path)
            for key, code in (("busy", 503), ("expired", 401)):
                if s[key]:
                    s[key] -= 1
                    self.send_response(code)
                    self.send_header("Content-Length", "2")
                    self.end_headers()
                    self.wfile.write(b"{}")
                    return
            if "missing" in self.path:
                self.send_error(404)
                return
            if "alt=media" not in self.path:
                out = json.dumps({"id": "x", "size": str(len(BODY)), "md5Checksum": s["md5"]}).encode()
                self.send_response(200)
                self.send_header("Content-Length", str(len(out)))
                self.end_headers()
                self.wfile.write(out)
                return
            rng = self.headers.get("Range") if s["ranges"] else None
            part = BODY[int(rng[6:-1]):] if rng else BODY
            self.send_response(206 if rng else 200)
            self.send_header("Content-Length", str(len(part)))
            self.end_headers()
            if s["cut"]:
                s["cut"] -= 1
                part = part[:len(part) // 3]
                self.close_connection = True
            self.wfile.write(part)

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    monkeypatch.setattr(gdrive, "API", f"http://127.0.0.1:{srv.server_port}")
    monkeypatch.setenv("no_proxy", "127.0.0.1")
    monkeypatch.setattr(gdrive, "_post", lambda *a: {"access_token": "t", "expires_in": 3600})
    monkeypatch.setattr(gdrive.Drive, "pause", 0.01)
    yield s, gdrive.Drive({"refresh_token": "r", "client_id": "c", "client_secret": "s", "email": "e@x"})
    srv.shutdown()


@pytest.mark.parametrize("ranges", [True, False])
def test_a_cut_download_is_finished_not_accepted(google, tmp_path, ranges):
    s, d = google
    s.update(cut=2 if ranges else 1, ranges=ranges)
    d.download("x", tmp_path / "a.m4a")
    assert (tmp_path / "a.m4a").read_bytes() == BODY and not (tmp_path / "a.m4a.part").exists()
    assert any(x.startswith("bytes=") for x in s["log"])


def test_a_damaged_download_is_thrown_away(google, tmp_path):
    s, d = google
    s["md5"] = "0" * 32
    with pytest.raises(RuntimeError, match="whole"):
        d.download("x", tmp_path / "a.m4a")
    assert not list(tmp_path.iterdir())


def test_busy_and_expired_are_tried_again(google):
    s, d = google
    s.update(busy=2, expired=1)
    assert d.meta("x")["id"] == "x"


def test_a_clear_no_is_not_repeated(google):
    s, d = google
    with pytest.raises(gdrive.DriveError) as e:
        d.meta("missing")
    assert e.value.no_access and len(s["log"]) == 1


def test_no_connection_is_offline(google, monkeypatch):
    monkeypatch.setattr(gdrive, "API", "http://127.0.0.1:9")
    with pytest.raises(gdrive.Offline):
        google[1].meta("x")
