"""Fast tests that need no speech models (run on every build)."""
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))

import core  # noqa: E402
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


def test_names_can_be_swapped():
    md, n = core.rename_speakers("[00:00:01] **A:** satu\n[00:00:02] **B:** dua\n**A:** tetap", {"A": "B", "B": "A"})
    assert n == 2 and md == "[00:00:01] **B:** satu\n[00:00:02] **A:** dua\n**A:** tetap"


def test_a_one_word_answer_keeps_its_own_voice():
    s = {"start": 0, "end": 5, "text": "", "words": [[0, .5, " Sudah", .9], [.5, 1, " lama?", .9], [1.5, 2, " Ya.", .9], [2.6, 3, " Sejak", .9], [3, 3.4, " kapan?", .9]]}
    lines, _ = label_lines([s], [(0, 1.1, 0), (1.4, 2.1, 1), (2.5, 3.5, 0)])
    assert [(a, b) for _, a, b in lines] == [("Speaker 1", "Sudah lama?"), ("Speaker 2", "Ya."), ("Speaker 1", "Sejak kapan?")]


def test_a_voice_change_one_word_off_moves_to_the_end_of_the_sentence():
    w = [[0, .4, " kelas", .9], [.4, .8, " tiga.", .9], [.9, 1.3, " Benangnya", .9], [1.3, 1.6, " dulu", .9]]
    s = {"start": 0, "end": 2, "text": "", "words": w}
    assert [t for *_, t in label_lines([s], [(0, .4, 0), (.41, 2, 1)])[0]] == ["kelas tiga.", "Benangnya dulu"]
    assert [t for *_, t in label_lines([s], [(0, 1.28, 0), (1.31, 2, 1)])[0]] == ["kelas tiga.", "Benangnya dulu"]


def test_unreadable_settings_are_set_aside(tmp_path):
    f = tmp_path / core.PROJECT_FILE
    f.write_text('{"glossary": [["uma", ', encoding="utf-8")
    core.Project(tmp_path).save_vocab(["marapu"])
    kept = list(tmp_path.glob("rangnge-project (unreadable *"))
    assert kept and "uma" in kept[0].read_text(encoding="utf-8")


def test_settings_changed_elsewhere_survive(tmp_path):
    mine, other = core.Project(tmp_path), core.Project(tmp_path)
    mine.save()
    other.save_glossary([("uma", "rumah")])
    mine.set_setting("voice_library", True)
    mine.add_speaker("Ibu")
    p = core.Project(tmp_path)
    assert p.load_glossary() == [("uma", "rumah")] and p.load_speakers() == ["Ibu"] and p.settings["voice_library"]


def test_checkpoints_leave_with_the_recording(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "app"))
    d = tmp_path / "x"
    d.mkdir()
    a, b = d / "a.m4a", tmp_path / "b.m4a"
    a.write_bytes(b"1")
    b.write_bytes(b"1")
    for f in (a, b):
        core.write_safe(core.checkpoint_file(f, {}), json.dumps({"audio": str(f), "segments": []}))
    old = core.checkpoint_file(a, {})
    a.write_bytes(b"longer")
    assert core.checkpoint_file(a, {}) != old, "another recording under the same name starts afresh"
    assert core.drop_checkpoints(d) == 1 and core.checkpoint_file(b, {}).exists()


def test_a_model_without_its_word_list_is_not_complete(tmp_path):
    for f in ("model.bin", "config.json", "tokenizer.json"):
        (tmp_path / f).write_text("x")
    assert core.valid_model_dir(tmp_path) is None
    (tmp_path / "vocabulary.txt").write_text("x")
    assert core.valid_model_dir(tmp_path) == tmp_path and "vocabulary.*" in core.MODEL_FILES
