"""The real speech model on real sound (two computer voices). Needs espeak-ng and downloads about 0.5 GB.

    python tests/real_ears.py
"""
import re
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
import numpy as np  # noqa: E402

import core  # noqa: E402
import transcript  # noqa: E402
from speakers import SpeakerFinder, label_lines  # noqa: E402

TALK = [("id+f2", "Selamat pagi. Terima kasih sudah mau berbicara dengan saya hari ini."),
        ("id+m3", "Selamat pagi. Rumah ini dibangun oleh kakek saya, waktu saya masih kecil."),
        ("id+f2", "Siapa yang membantu membangun rumah itu?"),
        ("id+m3", "Semua orang di kampung datang membantu. Mereka membawa kayu dan bambu dari hutan.")]


def main():
    d = Path(tempfile.mkdtemp())
    parts = []
    for i, (voice, text) in enumerate(TALK):
        f = d / f"{i}.wav"
        subprocess.run(["espeak-ng", "-v", voice, "-s", "135", "-w", str(f), text], check=True)
        parts += [core.decode(f), np.zeros(core.SR, dtype="float32")]
    sound = np.concatenate(parts)
    ears, steps, never = core.Transcriber(), [], (lambda: False)
    segs, meta = ears.run(sound, "small", "cpu", "id", ["kampung"], lambda *a: None, never, on_checkpoint=lambda x: steps.append(list(x)))
    said = " ".join(s["text"] for s in segs)
    print(f"{len(sound) / core.SR:.0f} s ->", said)
    want, got = set(re.findall(r"\w+", " ".join(t for _, t in TALK).lower())), set(re.findall(r"\w+", said.lower()))
    print(f"words found: {len(want & got)} of {len(want)}")
    assert len(want & got) > len(want) * .6
    times = [w[0] for s in segs for w in s["words"]]
    assert times == sorted(times) and times[-1] < meta["duration"]

    again, _ = ears.run(sound, "small", "cpu", "id", [], lambda *a: None, never, resume=steps[-1])
    assert again == segs, "a finished checkpoint is used as it is"
    half = segs[:len(segs) // 2] or segs[:1]
    rest, _ = ears.run(sound, "small", "cpu", "id", [], lambda *a: None, never, resume=half)
    assert rest[:len(half)] == half and rest[-1]["end"] > half[-1]["end"] and rest[-1]["end"] <= meta["duration"] + 1

    turns = SpeakerFinder().find(sound, threads=2, num_speakers=2)
    lines, order = label_lines(segs, turns)
    doc = transcript.Doc(title="uji", lines=[transcript.Line(int(t), who, x) for t, who, x in lines])
    print(transcript.serialize(doc))
    assert lines and all(who for _, who, _ in lines) and len(order) == 2


main()
