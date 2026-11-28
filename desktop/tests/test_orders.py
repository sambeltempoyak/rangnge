"""The engine order pipeline against a pretend Google Drive (no network)."""
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))


class FakeDrive:
    email = "rangnge.engine@gmail.com"

    def __init__(self):
        self.files = {}
        self.created = 0

    def add(self, fid, name, content, props=None):
        self.files[fid] = {"id": fid, "name": name, "content": content, "properties": props or {},
                           "owners": [{"displayName": "Berta", "emailAddress": "berta@example.org"}]}

    def find_orders(self, state="queued"):
        return [f for f in self.files.values() if f["properties"].get("rangnge_engine") == self.email
                and f["properties"].get("rangnge_state") == state]

    def read_text(self, fid):
        c = self.files[fid]["content"]
        return c.decode() if isinstance(c, bytes) else c

    def read_json(self, fid):
        return json.loads(self.read_text(fid))

    def download(self, fid, dest, on_progress=None, is_cancelled=lambda: False):
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(self.files[fid]["content"])
        on_progress and on_progress(1.0)
        return len(self.files[fid]["content"])

    def update_text(self, fid, text, mime="text/plain"):
        assert fid in self.files, "the engine must never create files"
        self.files[fid]["content"] = text

    def set_properties(self, fid, props):
        self.files[fid]["properties"].update(props)


def web_order(drive, oid="order-1"):
    drive.add("aud", "wawancara.m4a", b"AUDIO" * 100)
    drive.add("tx", "wawancara.transcript.md", "---\nstatus: queued\n---\n")
    drive.add("proj", "rangnge-project.json", json.dumps({"glossary": [["uma", "uma (rumah)"]], "settings": {}}))
    sc = {"app": "Rangnge", "version": 2, "source": "wawancara.m4a",
          "order": {"id": oid, "engine": drive.email, "mode": "full", "by": {"name": "Berta", "email": "berta@example.org"},
                    "language": "id", "speakers": "auto", "description": "FGD about weaving", "recorded": "2026-11-20",
                    "audio": {"id": "aud", "name": "wawancara.m4a", "size": 500}, "transcript_id": "tx", "project_id": "proj"},
          "status": {"state": "queued"}, "history": [{"at": "2026-11-28T09:00:00+00:00", "what": "ordered", "by": "berta"}]}
    drive.add("sc", "wawancara.rangnge.json", json.dumps(sc), {"rangnge_engine": drive.email, "rangnge_state": "queued"})


def test_full_order_cycle(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    import importlib
    import core
    importlib.reload(core)
    import orders
    importlib.reload(orders)
    d = FakeDrive()
    web_order(d)
    book = orders.OrderBook()
    new = orders.sync(d, book)
    assert len(new) == 1 and new[0]["user"]["name"] == "Berta" and new[0]["description"] == "FGD about weaving"
    assert orders.sync(d, book) == []                     # same order is not listed twice
    o = new[0]
    audio = orders.download(d, book, o)
    assert audio.exists() and audio.read_bytes().startswith(b"AUDIO")
    assert (audio.parent / "rangnge-project.json").exists()
    assert d.files["sc"]["properties"]["rangnge_state"] == "downloaded"
    assert "Berta" in str(audio.parent.parent.name)
    # pretend the transcriber ran
    (audio.with_name(audio.stem + ".transcript.md")).write_text("---\nstatus: draft\n---\n\n[00:00:01] **Speaker 1:** halo\n", encoding="utf-8")
    sc = json.loads(audio.with_name(audio.stem + ".rangnge.json").read_text(encoding="utf-8"))
    sc["result"] = {"meta": {"duration": 61.0}, "voices": {"Speaker 1": {"seconds": 40, "sample": [1, 6]}}}
    audio.with_name(audio.stem + ".rangnge.json").write_text(json.dumps(sc), encoding="utf-8")
    orders.mark_transcribed(book, o)
    assert o["state"] == "transcribed" and o["voices"] == ["Speaker 1"] and o["duration"] == 61.0
    assert orders.send_back(d, book, o)
    assert "Speaker 1:** halo" in d.files["tx"]["content"]
    remote = json.loads(d.files["sc"]["content"])
    assert remote["status"]["state"] == "done" and remote["result"]["voices"]
    assert [h["what"] for h in remote["history"]][-3:] == ["downloaded to the engine", "transcribed", "sent back to the user's Drive"]
    assert d.files["sc"]["properties"]["rangnge_state"] == "done"
    assert set(d.files) == {"aud", "tx", "proj", "sc"}      # nothing new created in the user's Drive
    assert orders.auto_clear(book, hours=0) == 1
    assert o["state"] == "cleared" and not Path(o["cache"]).exists()
    book2 = orders.OrderBook()                            # history survives
    assert book2.get("order-1")["state"] == "cleared" and book2.get("order-1")["file"] == "wawancara.m4a"


def test_newer_order_supersedes(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    import importlib
    import core
    importlib.reload(core)
    import orders
    importlib.reload(orders)
    d = FakeDrive()
    web_order(d)
    book = orders.OrderBook()
    o = orders.sync(d, book)[0]
    audio = orders.download(d, book, o)
    (audio.with_name(audio.stem + ".transcript.md")).write_text("x", encoding="utf-8")
    sc = json.loads(d.files["sc"]["content"])
    sc["order"]["id"] = "order-2"                         # the user re-sent meanwhile
    d.files["sc"]["content"] = json.dumps(sc)
    assert not orders.send_back(d, book, o)
    assert o["state"] == "superseded" and d.files["tx"]["content"].startswith("---\nstatus: queued")
