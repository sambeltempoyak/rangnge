"""The engine order pipeline against a pretend Google Drive (no network)."""
import datetime as dt
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
import orders  # noqa: E402
from gdrive import DriveError, Offline  # noqa: E402

BERTA = "berta@example.org"


@pytest.fixture(autouse=True)
def laptop(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))


class FakeDrive:
    email = "engine@example.org"

    def __init__(self):
        self.files, self.gone, self.offline_after = {}, set(), None

    def add(self, fid, name, content, props=None, owner=BERTA, **x):
        self.files[fid] = {"id": fid, "name": name, "content": content, "properties": props or {}, "mimeType": "text/plain",
                           "owners": [{"displayName": "Berta", "emailAddress": owner}], **x}

    def _get(self, fid):
        if self.offline_after is not None:
            self.offline_after -= 1
            if self.offline_after < 0:
                raise Offline()
        if fid in self.gone or fid not in self.files:
            raise DriveError(404, "not found")
        return self.files[fid]

    def find_orders(self, state="queued"):
        return [f for f in self.files.values() if f["properties"].get("rangnge_engine") == self.email
                and f["properties"].get("rangnge_state") == state and f["id"] not in self.gone]

    def meta(self, fid):
        f = self._get(fid)
        return {**f, "size": str(len(f["content"]))}

    def read_text(self, fid):
        c = self._get(fid)["content"]
        return c.decode() if isinstance(c, bytes) else c

    def read_json(self, fid):
        return json.loads(self.read_text(fid))

    def download(self, fid, dest, on_progress=None, is_cancelled=lambda: False):
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(self._get(fid)["content"])

    def update_text(self, fid, text, mime="text/plain"):
        self._get(fid)["content"] = text                 # the engine never creates files

    def set_properties(self, fid, props):
        self._get(fid)["properties"].update(props)


def web_order(drive, n=1, owner=BERTA, mode="full", **over):
    drive.add(f"aud{n}", f"wawancara {n}.m4a", b"AUDIO" * 100, owner=owner)
    drive.add(f"tx{n}", f"wawancara {n}.transcript.md", over.pop("text", "---\nstatus: queued\n---\n"), owner=owner)
    drive.add("proj", "rangnge-project.json", json.dumps({"glossary": [["uma", "uma (rumah)"]], "settings": {}}), owner=owner)
    order = {"id": f"order-{n}", "engine": drive.email, "mode": mode, "by": {"name": "Berta S.", "email": owner}, "language": "id",
             "speakers": "auto", "description": "FGD about weaving", "recorded": "2026-11-20", "audio": {"id": f"aud{n}", "name": "x.m4a", "size": 5},
             "transcript_id": f"tx{n}", "project_id": "proj", **over}
    drive.add(f"sc{n}", f"wawancara {n}.rangnge.json", json.dumps({"app": "Rangnge", "version": 2, "order": order, "status": {"state": "queued"},
              "history": [{"at": "2026-11-28T09:00:00+00:00", "what": "ordered", "by": "berta"}]}), {"rangnge_engine": drive.email, "rangnge_state": "queued"}, owner=owner)


def book(known=(BERTA,)):
    b = orders.OrderBook()
    b.known.update({k: "2026" for k in known})
    return b


def transcribe(b, o, text="[00:00:01] **Speaker 1:** uma besar\n"):
    audio = orders.local_audio(o)
    audio.with_name(audio.stem + ".transcript.md").write_text(text, encoding="utf-8")
    sc = audio.with_name(audio.stem + ".rangnge.json")
    d = json.loads(sc.read_text(encoding="utf-8"))
    d["result"] = {"meta": {"duration": 12.0}, "segments": [], "turns": [[0, 5, 0], [5, 9, 1]], "order": {"0": 1, "1": 2}, "voices": {"Speaker 1": {"seconds": 5}}}
    sc.write_text(json.dumps(d), encoding="utf-8")
    orders.mark_transcribed(b, o)


def state(d, n=1):
    return d.files[f"sc{n}"]["properties"]["rangnge_state"]


def test_full_cycle():
    d, b = FakeDrive(), book()
    web_order(d)
    [o] = orders.sync(d, b)
    assert o["state"] == "listed" and o["user"] == {"name": "Berta S.", "email": BERTA} and o["file"] == "wawancara 1.m4a"
    assert orders.sync(d, b) == [], "the same order is not listed twice"
    audio = orders.download(d, b, o)
    assert audio.read_bytes().startswith(b"AUDIO") and (audio.parent / "rangnge-project.json").exists() and state(d) == "downloaded"
    transcribe(b, o)
    assert orders.send_all(d, b) == (1, [])
    sc = json.loads(d.files["sc1"]["content"])
    assert state(d) == "done" and d.files["sc1"]["properties"]["rangnge_empty"] == "0" and "uma besar" in d.files["tx1"]["content"]
    assert [h["what"] for h in sc["history"]] == ["ordered", "downloaded to the engine", "transcribed", "sent back to the user's Drive"] and sc["version"] == 2
    o["times"]["sent"] = (dt.datetime.now().astimezone() - dt.timedelta(hours=2)).isoformat()
    assert orders.auto_clear(b) == 1 and not audio.parent.exists() and b.get(o["id"])["state"] == "cleared"
    assert "uma besar" not in b.path.read_text(encoding="utf-8")


def test_a_new_person_needs_one_yes():
    d, b = FakeDrive(), book(())
    web_order(d, 1)
    web_order(d, 2)
    a, c = orders.sync(d, b)
    assert a["state"] == c["state"] == "asks" and BERTA in a["why"][0] and state(d) == "queued"
    orders.accept(b, a)
    assert a["state"] == c["state"] == "listed" and BERTA in orders.OrderBook().known


def test_an_order_cannot_borrow_someone_elses_files():
    d, b = FakeDrive(), book()
    d.add("private", "diary.transcript.md", "secret", owner=d.email)
    d.add("voice", "rekaman pribadi.m4a", b"x", owner="other@example.org")
    web_order(d, 1, transcript_id="private")
    web_order(d, 2, audio={"id": "voice"})
    one, two = orders.sync(d, b)
    assert one["state"] == two["state"] == "asks" and "diary" in one["why"][0] and "other@example.org" in two["why"][0]
    orders.accept(b, one)
    assert two["state"] == "asks", "a yes to one order is not a yes to a foreign file in another"


def test_the_name_in_an_order_is_only_believed_with_the_right_account():
    d, b = FakeDrive(), book()
    web_order(d, by={"name": "Ejak", "email": "ejak@example.org"})
    assert orders.sync(d, b)[0]["user"] == {"name": "Berta", "email": BERTA}


@pytest.mark.parametrize("over,word", [({"transcript_id": "proj"}, "not a transcript"), ({"audio": {"id": "proj"}}, "not a recording"),
                                       ({"audio": {"id": "nope"}}, "could not open"), ({"audio": None}, "damaged")])
def test_impossible_orders_are_refused_and_the_person_is_told(over, word):
    d, b = FakeDrive(), book()
    web_order(d, 1, **over)
    web_order(d, 2)
    assert [o["id"] for o in orders.sync(d, b)] == ["order-2"], "the good order goes on"
    assert state(d) == "failed" and word in json.loads(d.files["sc1"]["content"])["status"]["message"]


def test_a_file_that_is_no_json_at_all():
    d, b = FakeDrive(), book()
    web_order(d)
    d.files["sc1"]["content"] = "not json"
    assert orders.sync(d, b) == [] and state(d) == "failed" and d.files["sc1"]["content"] == "not json"


def test_cancelled_while_waiting_and_while_working():
    d, b = FakeDrive(), book()
    for n in (1, 2, 3):
        web_order(d, n)
    a, c, e = orders.sync(d, b)
    d.set_properties("sc1", {"rangnge_state": "cancelled"})
    assert orders.download(d, b, a) is None and a["state"] == "superseded" and state(d) == "cancelled"
    for o in (c, e):
        orders.download(d, b, o)
        transcribe(b, o)
    d.gone.add("sc2")                                        # access taken away
    assert orders.send_all(d, b) == (1, []) and c["state"] == "superseded" and e["state"] == "sent"


def test_a_newer_order_replaces_the_older():
    d, b = FakeDrive(), book()
    web_order(d)
    [o] = orders.sync(d, b)
    web_order(d, id="again")
    [new] = orders.sync(d, b)
    assert new["id"] == "again" and o["state"] == "superseded"


def test_failures_reach_the_person_even_later():
    d, b = FakeDrive(), book()
    web_order(d)
    [o] = orders.sync(d, b)
    orders.download(d, b, o)
    b.fail(o, "InvalidDataError: moov atom", "The recording could not be read.")
    d.offline_after = 0
    with pytest.raises(Offline):
        orders.tell_failures(d, b)
    d.offline_after = None
    b2 = orders.OrderBook()
    assert orders.tell_failures(d, b2) == 1 and orders.tell_failures(d, b2) == 0
    side = json.loads(d.files["sc1"]["content"])
    assert state(d) == "failed" and side["status"]["message"] == "The recording could not be read." and "moov" not in json.dumps(side)


def test_offline_right_after_the_recording_arrived():
    d, b = FakeDrive(), book()
    web_order(d)
    [o] = orders.sync(d, b)
    d.offline_after = 4                                      # state, recording, order file, settings … and gone
    assert orders.download(d, b, o) and o["state"] == "downloaded" and state(d) == "queued"
    d.offline_after = None
    assert orders.sync(d, b) == [] and state(d) == "downloaded"


def test_offline_while_sending_loses_nothing():
    d, b = FakeDrive(), book()
    web_order(d)
    [o] = orders.sync(d, b)
    orders.download(d, b, o)
    transcribe(b, o)
    for k in range(6):
        d.offline_after = k
        try:
            orders.send_all(d, b)
        except Offline:
            assert o["state"] == "transcribed" and state(d) == "downloaded"
    d.offline_after = None
    orders.send_all(d, b)
    assert o["state"] == "sent" and state(d) == "done"


def test_finding_speakers_never_overwrites_newer_words():
    d, b = FakeDrive(), book()
    web_order(d, mode="speakers", text="[00:00:01] Motif lama\n[00:00:06] ya\n")
    [o] = orders.sync(d, b)
    orders.download(d, b, o)
    transcribe(b, o, "[00:00:01] **Speaker 1:** Motif lama\n[00:00:06] **Speaker 2:** ya\n")
    d.files["tx1"]["content"] = "[00:00:01] Motif lama sekali\n[00:00:06] ya\n"
    orders.send_all(d, b)
    assert d.files["tx1"]["content"] == "[00:00:01] **Speaker 1:** Motif lama sekali\n[00:00:06] **Speaker 2:** ya\n"


def test_after_a_crash_nothing_is_stuck():
    d, b = FakeDrive(), book()
    web_order(d, 1)
    web_order(d, 2)
    a, c = orders.sync(d, b)
    orders.download(d, b, a)
    b.set(a, "transcribing")
    b.set(c, "transcribing")
    b = orders.OrderBook()
    assert b.recover() == 2 and b.get("order-1")["state"] == "downloaded" and b.get("order-2")["state"] == "listed"


def test_names_from_outside_stay_inside_the_cache():
    o = {"id": "../../x", "file": "..\\..\\CON.m4a:evil", "user": {"name": "../..", "email": ""}}
    p = orders.local_audio(o)
    assert orders.cache_root() == p.parent.parent.parent and ".." not in p.parts and p.suffix == ".audio"
    assert orders._safe("NUL.txt") == "_NUL.txt"


def test_a_damaged_book_is_set_aside():
    b = book()
    b.save()
    b.path.write_text("{oops", encoding="utf-8")
    assert orders.OrderBook().orders == {} and list(b.path.parent.glob("engine-orders (unreadable*"))


def test_old_recordings_of_failed_orders_do_not_stay():
    d, b = FakeDrive(), book()
    web_order(d)
    [o] = orders.sync(d, b)
    audio = orders.download(d, b, o)
    b.fail(o, "x")
    assert orders.auto_clear(b) == 0 and audio.exists()
    o["times"]["failed"] = (dt.datetime.now().astimezone() - dt.timedelta(days=8)).isoformat()
    assert orders.auto_clear(b) == 1 and not audio.exists() and o["state"] == "failed"


def test_the_web_app_can_say_every_reason_in_indonesian():
    import re
    app = Path(__file__).resolve().parents[1] / "app"
    web = (app.parents[1] / "web/js/i18n.js").read_text(encoding="utf-8")
    code = (app / "orders.py").read_text(encoding="utf-8")
    view = (app / "engine_view.py").read_text(encoding="utf-8")
    tell = re.search(r"TELL = \{(.*?)\}", view, re.S).group(1)
    said = re.findall(r': "([^"]+)"', tell) + re.findall(r'tell="([^"]+)"', code) + re.findall(r'"(The engine (?:stopped|could not finish)[^"]+)"', code + view)
    assert len(said) >= 8 and [s for s in said if s not in web] == []


def test_two_threads_can_write_the_order_book_at_once(tmp_path):
    import threading
    book = orders.OrderBook(tmp_path / "engine-orders.json")
    book.orders = {str(n): {"id": str(n), "state": "listed"} for n in range(6)}
    wrong = []

    def work(n):
        try:
            for k in range(25):
                book.set(book.orders[str(n)], ("downloaded", "transcribing")[k % 2], **{f"note{k}": k})
        except Exception as e:  # noqa: BLE001
            wrong.append(e)
    ts = [threading.Thread(target=work, args=(n,)) for n in range(6)]
    [t.start() for t in ts], [t.join() for t in ts]
    assert wrong == [] and [f.name for f in tmp_path.iterdir()] == ["engine-orders.json"]
    assert all(o["note24"] == 24 for o in orders.OrderBook(book.path).orders.values())
