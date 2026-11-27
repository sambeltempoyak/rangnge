"""Fast tests that need no speech models (run on every build)."""
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))

import core  # noqa: E402
import engine  # noqa: E402
from speakers import VoiceLibrary, label_lines, suggest  # noqa: E402


def seg(s, e, text):
    ws = text.split()
    d = (e - s) / len(ws)
    return {"start": s, "end": e, "text": text, "words": [[s + i * d, s + (i + 1) * d, " " + w, 0.9]
                                                           for i, w in enumerate(ws)]}


def test_label_lines_splits_on_voice_change():
    segs = [seg(0, 4, "apa kabar bapak hari ini"), seg(4, 8, "baik baik saja terima kasih")]
    turns = [(0, 4.1, 7), (4.1, 8, 3)]
    lines, order = label_lines(segs, turns)
    assert [l[1] for l in lines] == ["Speaker 1", "Speaker 2"]
    assert order == {7: 1, 3: 2}
    # a voice change inside one Whisper segment splits the line
    lines, _ = label_lines([seg(0, 8, "satu dua tiga empat lima enam tujuh delapan")], turns)
    assert len(lines) == 2 and lines[1][0] >= 4


def test_project_migrates_transkrip_settings(tmp_path):
    old = tmp_path / ".transkrip"
    old.mkdir()
    (old / "glossary.csv").write_text("heard,correct\numa,uma (rumah)\n", encoding="utf-8")
    (old / "speakers.txt").write_text("Pak Umbu\n", encoding="utf-8")
    p = core.Project(tmp_path)
    assert p.load_glossary() == [("uma", "uma (rumah)")]
    assert p.load_speakers() == ["Pak Umbu"]
    p.ensure()
    assert json.loads((tmp_path / core.PROJECT_FILE).read_text(encoding="utf-8"))["speakers"][0]["name"] == "Pak Umbu"


def test_write_in_place_keeps_file_identity(tmp_path):
    f = tmp_path / "a.transcript.md"
    f.write_text("old", encoding="utf-8")
    before = os.stat(f).st_ino
    core.write_in_place(f, "new")
    assert os.stat(f).st_ino == before and f.read_text(encoding="utf-8") == "new"


def test_engine_finds_web_requests_only(tmp_path):
    a = tmp_path / "x.wav"
    a.write_bytes(b"RIFF")
    assert engine.scan([str(tmp_path)]) == []
    core.write_json(core.sidecar_path(a), {"request": {"engine": "laptop", "by": "b@x"}, "status": {"state": "queued"}})
    (tmp_path / "x.transcript.md").write_text("---\nstatus: queued\n---\n", encoding="utf-8")
    jobs = engine.scan([str(tmp_path)])
    assert len(jobs) == 1 and jobs[0][1]["by"] == "b@x"
    assert not core.has_transcript(a)
    engine.set_status(a, "done", 1.0)
    assert engine.scan([str(tmp_path)]) == []


def test_rename_speaker_and_glossary():
    md = "[00:00:01] **Speaker 1:** uma besar\n[00:00:05] **Speaker 2:** ya\n"
    md, n = core.rename_speaker(md, "Speaker 1", "Pak Umbu")
    assert n == 1 and "**Pak Umbu:**" in md
    md, k = core.apply_glossary(md, [("uma", "uma (rumah)")])
    assert k == 1 and "uma (rumah) besar" in md


def test_voice_library_suggests_one_person_per_voice(tmp_path):
    lib = VoiceLibrary(tmp_path)
    lib.add("Ejak", [1.0, 0.0, 0.0])
    lib.add("Berta", [0.0, 1.0, 0.0])
    voices = {"Speaker 1": {"print": [0.9, 0.1, 0.0]}, "Speaker 2": {"print": [0.1, 0.95, 0.0]}}
    suggest(voices, VoiceLibrary(tmp_path))
    assert voices["Speaker 1"]["suggestion"][0] == "Ejak"
    assert voices["Speaker 2"]["suggestion"][0] == "Berta"
