"""Both apps must read, correct and export a transcript the same way (tests/shared)."""
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "desktop" / "app"))
import transcript as T  # noqa: E402
from speakers import _speaker_at  # noqa: E402

X = json.loads((ROOT / "tests/shared/input.json").read_text(encoding="utf-8"))
WANT = json.loads((ROOT / "tests/shared/expected.json").read_text(encoding="utf-8"))


def after(fn):
    d = T.parse(X["md"])
    r = fn(d)
    return {"r": r, "lines": [[x.t, x.spk, x.text] for x in d.lines]}


def results():
    def doc():
        return T.parse(X["md"])
    p = T.anonymous(doc(), X["profiles"], X["hide"])
    yield "roundTrip", T.serialize(doc())
    yield "glossary", after(lambda d: T.apply_glossary(d, X["glossary"]))
    yield "glossaryTwice", after(lambda d: (T.apply_glossary(d, X["glossary"]), T.apply_glossary(d, X["glossary"]))[1])
    yield "rename", after(lambda d: T.rename_speakers(d, X["rename"]))
    yield "doubt", sorted(T.doubt_lines(doc().lines, X["segments"]))
    yield "learned", T.learned(doc(), X["segments"])
    yield "text", T.to_text(doc())
    yield "srt", T.to_srt(doc(), X["duration"], X["segments"])
    yield "replace", [after(lambda d, o=o: T.replace_all(d, o["find"], o["rep"], o["word"], o["matchCase"])) for o in X["replace"]]
    yield "split", [after(lambda d, o=o: T.split_line(d, o["line"], o["at"], X["segments"], o["now"])) for o in X["split"]]
    yield "merge", [after(lambda d, i=i: T.merge_up(d, i)) for i in X["merge"]]
    yield "anonymous", {"text": p.text, "codes": p.codes, "title": p.title, "key": p.key, "check": p.check}
    yield "stem", [T.safe_stem("uji Rambu", p.codes), T.safe_stem("rekaman 3", p.codes)]


@pytest.mark.parametrize("name,got", list(results()), ids=lambda x: x if isinstance(x, str) and len(x) < 20 else "")
def test_same_as_the_web_app(name, got):
    assert got == WANT[name]


def test_every_shared_answer_is_checked():
    assert {n for n, _ in results()} == set(WANT)


def test_finding_speakers_again_keeps_corrections():
    segs = [{"start": 0.0, "end": 6.0, "text": "", "words": [[0.1, .5, " Kapan", .9], [.5, 1.0, " mulai?", .9], [3.0, 3.5, " Sejak", .9], [3.5, 4.0, " kecil.", .9]]},
            {"start": 8.0, "end": 11.0, "text": "", "words": [[8.1, 8.6, " Motip", .4], [8.6, 9.2, " ini", .9], [9.2, 10, " lama.", .9]]}]
    turns = [(0.0, 1.2, 4), (2.9, 4.2, 1), (8.0, 10.2, 1)]
    d = T.parse("[00:00:00] Kapan mulai? Sejak kecil.\n[00:00:08] **Ibu:** Motif ini sudah lama sekali.\n[00:00:40] Catatan saya.")
    order = {}
    T.relabel(d, segs, turns, _speaker_at, lambda k: f"Speaker {order.setdefault(k, len(order) + 1)}")
    assert [(x.t, x.spk, x.text) for x in d.lines] == [
        (0, "Speaker 1", "Kapan mulai?"), (3, "Speaker 2", "Sejak kecil."),
        (8, "Speaker 2", "Motif ini sudah lama sekali."), (40, None, "Catatan saya.")]


def test_relabel_works_without_word_times():
    d = T.parse("[00:00:00] satu dua tiga empat\n[00:00:05] lima")
    T.relabel(d, [], [(0, 4, 0), (5, 9, 1)], _speaker_at, lambda k: f"V{k}")
    assert [x.spk for x in d.lines] == ["V0", "V1"]
