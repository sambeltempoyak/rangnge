"""The real window, off screen, with pretend ears: no speech models and no network needed."""
import json
import os
import sys
import time
from pathlib import Path

import numpy as np
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
pytest.importorskip("PySide6.QtWidgets")
from PySide6.QtCore import QSettings, Qt  # noqa: E402
from PySide6.QtGui import QTextCursor  # noqa: E402
from PySide6.QtWidgets import QApplication, QDialog, QMessageBox  # noqa: E402

import core  # noqa: E402
import engine_view  # noqa: E402
import gdrive  # noqa: E402
import gui  # noqa: E402
import orders  # noqa: E402
import test_orders as TO  # noqa: E402

app = QApplication.instance() or QApplication([])


def seg(t, words):
    ws = words.split()
    return {"start": t, "end": t + len(ws) * .5, "text": words, "avg_logprob": -.2, "no_speech_prob": 0.0,
            "words": [[t + i * .5, t + i * .5 + .5, " " + w, .9] for i, w in enumerate(ws)]}


HEARD = [seg(1, "apa kabar ibu?"), seg(5, "motip ini lama."), seg(9, "motip itu baru.")]
TURNS = [(1.0, 3.0, 0), (4.9, 10.9, 1)]


def pump(until=lambda: False, sec=5.0):
    end = time.time() + sec
    while time.time() < end and not until():
        app.processEvents()
        time.sleep(.005)
    assert until()


@pytest.fixture
def win(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "app"))
    QSettings.setDefaultFormat(QSettings.IniFormat)
    QSettings.setPath(QSettings.IniFormat, QSettings.UserScope, str(tmp_path / "ini"))
    monkeypatch.setattr(gui, "QSettings", lambda *a: QSettings(str(tmp_path / "s.ini"), QSettings.IniFormat))
    monkeypatch.setattr(gui, "decode", lambda p: np.zeros(core.SR * 12, dtype="float32") if b"bad" not in Path(p).read_bytes() else 1 / 0)
    monkeypatch.setattr(gui, "migrate_old_models", lambda log: 0)
    said = []
    monkeypatch.setattr(QMessageBox, "question", staticmethod(lambda *a, **k: said.append(a[2]) or QMessageBox.Yes))
    for k in ("warning", "information"):
        monkeypatch.setattr(QMessageBox, k, staticmethod(lambda *a, **k: said.append(a[2])))
    rec = tmp_path / "rekaman"
    rec.mkdir()
    (rec / "satu.wav").write_bytes(b"x")
    w = gui.MainWindow()
    w.said, w.rec = said, rec
    w.heard = [dict(s) for s in HEARD]
    w.worker.engine.run = lambda samples, *a, **k: ([json.loads(json.dumps(s)) for s in w.heard], {"model": "test", "engine": "this computer", "duration": len(samples) / core.SR})
    w.worker.finder.find = lambda *a, **k: TURNS
    w.set_mode("local")
    w.open_vault(rec)
    w.show()
    yield w
    w.dirty = False
    w.running = None
    w.close()


def transcribe(w):
    p = w.rec / "satu.wav"
    w.open_audio(p)
    w.transcribe_current()
    pump(lambda: w.running is None)
    return core.transcript_path(p)


def body(tp):
    return [x for x in tp.read_text(encoding="utf-8").splitlines() if x.startswith("[")]


def put(w, old, new):
    i = w.editor.toPlainText().index(old)
    c = w.editor.textCursor()
    c.setPosition(i)
    c.setPosition(i + len(old), QTextCursor.KeepAnchor)
    c.insertText(new)
    w.editor.setTextCursor(c)


def test_transcribe_correct_learn(win, monkeypatch):
    tp = transcribe(win)
    assert body(tp) == ["[00:00:01] **Speaker 1:** apa kabar ibu?", "[00:00:05] **Speaker 2:** motip ini lama.", "[00:00:09] **Speaker 2:** motip itu baru."]
    put(win, "motip", "motif")
    put(win, "motip", "motif")
    assert win.dirty and win.save_current() and "motip" not in tp.read_text(encoding="utf-8")

    def tick(dlg):
        for b in dlg.findChildren(gui.QCheckBox):
            b.setChecked(True)
        return QDialog.Accepted
    monkeypatch.setattr(QDialog, "exec", tick)
    win.learn_corrections()
    assert core.Project(win.rec).load_glossary() == [("motip", "motif")]


def test_speakers_again_keeps_corrections(win):
    tp = transcribe(win)
    put(win, "motip ini lama.", "motif ini sudah lama sekali.")
    win.worker.finder.find = lambda *a, **k: [(1.0, 3.0, 0), (4.9, 7.0, 1), (8.0, 10.9, 0)]
    win.redetect_speakers()
    pump(lambda: win.running is None)
    assert body(tp) == ["[00:00:01] **Speaker 1:** apa kabar ibu?", "[00:00:05] **Speaker 2:** motif ini sudah lama sekali.", "[00:00:09] **Speaker 1:** motip itu baru."]
    assert list((win.rec / ".rangnge/backups").iterdir())


def test_hearing_one_line_again(win, monkeypatch):
    tp = transcribe(win)
    put(win, "kabar", "KABAR")
    win.editor.setTextCursor(QTextCursor(win.editor.document().findBlock(win.editor.toPlainText().index("motip ini"))))
    assert win.editor.selected_span() == (5, 9)
    monkeypatch.setattr(QDialog, "exec", lambda d: QDialog.Accepted)
    win.heard = [seg(.3, "motif ini sudah lama.")]
    win.hear_again()
    pump(lambda: win.running is None)
    assert body(tp) == ["[00:00:01] **Speaker 1:** apa KABAR ibu?", "[00:00:05] **Speaker 2:** motif ini sudah lama.", "[00:00:09] **Speaker 2:** motip itu baru."]
    assert [s["text"] for s in win.segments] == ["apa kabar ibu?", "motif ini sudah lama.", "motip itu baru."] and win.segments[1]["start"] == 5.0
    assert "sudah" in win.editor.toPlainText()


def test_silence_changes_nothing(win):
    tp = transcribe(win)
    before = tp.read_text(encoding="utf-8")
    win.heard = []
    win.transcribe_current()
    pump(lambda: win.running is None)
    assert tp.read_text(encoding="utf-8") == before and "No speech" in win.said[-1]


def test_find_and_replace(win):
    transcribe(win)
    win.open_find()
    f = win.find_box
    f.find.setText("speaker")
    assert f.hits() == [], "speaker labels are not text"
    f.find.setText("motip")
    f.rep.setText("motif")
    assert len(f.hits()) == 2
    f.next()
    f.replace()
    assert win.editor.toPlainText().count("motif") == 1
    f.replace_all()
    assert win.editor.toPlainText().count("motif") == 2
    win.editor.undo()
    assert win.editor.toPlainText().count("motif") == 1
    f.close()


def test_changed_elsewhere(win):
    tp = transcribe(win)
    tp.write_text(tp.read_text(encoding="utf-8") + "[00:00:11] dari web\n", encoding="utf-8")
    win.look_again()
    assert "dari web" in win.editor.toPlainText(), "nothing typed here: show the newest"
    put(win, "kabar", "berita")
    tp.write_text("[00:00:01] versi lain\n", encoding="utf-8")
    assert win.save_current() and "berita" in tp.read_text(encoding="utf-8")
    assert any("versi lain" in b.read_text(encoding="utf-8") for b in (win.rec / ".rangnge/backups").iterdir())


def test_a_locked_file_is_not_forgotten(win, monkeypatch):
    tp = transcribe(win)
    put(win, "kabar", "berita")
    real = gui.write_in_place
    monkeypatch.setattr(gui, "write_in_place", lambda *a: (_ for _ in ()).throw(PermissionError("in use")))
    assert not win.save_current() and win.dirty
    monkeypatch.setattr(gui, "write_in_place", real)
    assert win.save_current() and "berita" in tp.read_text(encoding="utf-8")


def test_voices_swap_and_stay_anonymous(win, monkeypatch):
    tp = transcribe(win)
    sc = core.sidecar_path(win.rec / "satu.wav")
    d = json.loads(sc.read_text(encoding="utf-8"))
    d["result"]["voices"]["Speaker 1"]["suggestion"] = ["Ibu Rambu", .9, "strong"]
    sc.write_text(json.dumps(d), encoding="utf-8")
    dlg = gui.VoicesDialog(win, win.current_voices(), ["Ibu Rambu"], False, lambda t: None)
    assert dlg.result_map() == {}, "nobody is named by the machine"
    monkeypatch.setattr(gui.VoicesDialog, "exec", lambda self: QDialog.Accepted)
    monkeypatch.setattr(gui.VoicesDialog, "result_map", lambda self: {"Speaker 1": ("Speaker 2", False), "Speaker 2": ("Speaker 1", False)})
    win.open_voices_dialog()
    assert [x[11:26] for x in body(tp)] == ["**Speaker 2:** a"[:15], "**Speaker 1:** m"[:15], "**Speaker 1:** m"[:15]]


@pytest.mark.parametrize("kind", ["docx", "txt", "srt"])
def test_exports(win, monkeypatch, tmp_path, kind):
    transcribe(win)
    f = tmp_path / ("x." + kind)
    monkeypatch.setattr(gui.QFileDialog, "getSaveFileName", staticmethod(lambda *a: (str(f), "")))
    win.export(kind)
    raw = f.read_bytes()
    if kind == "docx":
        import io
        import zipfile
        raw = zipfile.ZipFile(io.BytesIO(raw)).read("word/document.xml")
    assert "motip ini lama." in raw.decode("utf-8")


def test_anonymous_export(win, monkeypatch, tmp_path):
    transcribe(win)
    put(win, "**Speaker 1:**", "**Ibu Rambu:**")
    put(win, "motip itu", "motip Rambu di Praijing itu")
    win.add_speaker_row({"name": "Ibu Rambu", "code": "P01"})
    got = {}
    monkeypatch.setattr(gui.MainWindow, "save_export", lambda self, stem, ext, data: got.update({stem + "." + ext: data.decode("utf-8")}) or tmp_path)
    dlg = gui.AnonymousDialog(win, win.doc_now(), win.speaker_profiles(), "Rambu 1")
    assert [dlg.words.item(i).data(Qt.UserRole) for i in range(dlg.words.count())] == ["Praijing"]
    dlg.words.item(0).setCheckState(Qt.Checked)
    dlg.key.setChecked(True)
    dlg.save("txt")
    text = got["transcript (anonymous).txt"]
    assert "Rambu" not in text and "Praijing" not in text and "P01: apa kabar" in text and "P01,Ibu Rambu" in got["transcript (key).csv"]


def test_an_order_from_start_to_finish(win, monkeypatch):
    d = TO.FakeDrive()
    for n in (1, 2, 3):
        TO.web_order(d, n)
    d.files["aud2"]["content"] = b"bad"
    d.gone.add("aud3")
    v = win.engine_view
    monkeypatch.setattr(v, "drive", lambda: d)
    monkeypatch.setattr(gdrive, "online", lambda *a: True)
    monkeypatch.setattr(gdrive, "metered", lambda: False)
    win.set_mode("engine")
    v.sync()
    pump(lambda: not v.busy and TO.state(d, 3) == "failed")
    a = v.book.get("order-1")
    assert a["state"] == "asks" and v.current_id == "order-1" and "Accept only" in v.preview.toPlainText() and TO.state(d) == "queued"
    v.accept(a)
    pump(lambda: not v.busy and win.running is None and TO.state(d, 1) == "done" and TO.state(d, 2) == "failed")
    assert "uma" not in d.files["tx1"]["content"] and "**Speaker 2:** motip ini lama." in d.files["tx1"]["content"]
    assert "could not be read" in json.loads(d.files["sc2"]["content"])["status"]["message"]
    assert not list(core.checkpoint_dir().iterdir())


def test_a_model_that_cannot_be_downloaded_is_not_the_orders_fault(win, monkeypatch):
    d, v = TO.FakeDrive(), win.engine_view
    TO.web_order(d)
    v.book.known[TO.BERTA] = "2026"
    monkeypatch.setattr(v, "drive", lambda: d)
    monkeypatch.setattr(gdrive, "metered", lambda: False)
    monkeypatch.setattr(gui.QMessageBox, "exec", lambda self: 0)

    def no_net(*a, **k):
        raise core.ModelDownloadError("no\n\nnet")
    win.worker.engine.run = no_net
    v.sync()
    pump(lambda: not v.busy and win.running is None and v.book.get("order-1") and v.book.get("order-1")["state"] == "downloaded" and v.book.get("order-1").get("message"))
    assert TO.state(d) == "downloaded"


def test_work_that_finishes_during_a_send_is_sent_right_after(win, monkeypatch):
    d, v, calls = TO.FakeDrive(), win.engine_view, []
    monkeypatch.setattr(v, "drive", lambda: d)
    monkeypatch.setattr(gdrive, "online", lambda *a: True)
    monkeypatch.setattr(gdrive, "metered", lambda: False)
    first, second = ({"id": i, "file": i + ".m4a", "state": "transcribed", "user": {}} for i in "ab")
    v.book.orders["a"] = first

    def send(_d, book, _log):
        calls.append(sorted(o["id"] for o in book.by_state("transcribed")))
        book.orders["b"] = second                       # done while "a" is on its way; "a" itself cannot be sent
        return 0, ["a.m4a: no"]
    monkeypatch.setattr(orders, "send_all", send)
    v.send_all()
    pump(lambda: len(calls) == 2 and not v.busy)
    for _ in range(40):
        app.processEvents()
        time.sleep(.005)
    assert calls == [["a"], ["a", "b"]]                 # once more, not for ever
