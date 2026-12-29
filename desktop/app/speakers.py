"""Who is speaking when: speaker detection, voice summaries and the (opt-in) voice library.

Runs fully offline on the processor with sherpa-onnx (no PyTorch):
  - pyannote segmentation 3.0 (MIT licence) finds speech turns,
  - 3D-Speaker CAM++ zh/en "common advanced" (Apache 2.0) turns a voice into a 192-number
    voiceprint, so turns by the same person can be grouped.
Both models together are about 30 MB and are downloaded once from the sherpa-onnx releases.

Voiceprints are biometric data (GDPR special category). The library is OFF by default, is
stored per project in rangnge-voices.json, and names are only ever *suggested* unless the
project explicitly allows automatic assignment.
"""
from __future__ import annotations

import tarfile
import urllib.request
from pathlib import Path
from typing import Callable

import numpy as np

from core import (SR, VOICES_FILE, Cancelled, keep_unreadable, models_dir, now_iso, read_json, with_retries,
                  write_json)

REL = "https://github.com/k2-fsa/sherpa-onnx/releases/download"
SEG_URL = f"{REL}/speaker-segmentation-models/sherpa-onnx-pyannote-segmentation-3-0.tar.bz2"
EMB_URL = f"{REL}/speaker-recongition-models/3dspeaker_speech_campplus_sv_zh_en_16k-common_advanced.onnx"
STRONG, MAYBE = 0.62, 0.45          # voiceprint similarity: "this is X" / "might be X"


def speaker_models_dir() -> Path:
    p = models_dir() / "speakers"
    p.mkdir(parents=True, exist_ok=True)
    return p


def _download(url: str, dest: Path):
    tmp = dest.with_suffix(dest.suffix + ".part")
    with urllib.request.urlopen(url, timeout=60) as r, open(tmp, "wb") as fh:
        want, got = int(r.headers.get("Content-Length") or 0), 0
        while b := r.read(1 << 16):
            fh.write(b)
            got += len(b)
    if want and got != want:                       # a cut connection can look like the end of the file
        raise OSError(f"only {got} of {want} bytes arrived")
    tmp.replace(dest)


def fetch_models(log: Callable[[str], None], is_cancelled) -> tuple[str, str]:
    d = speaker_models_dir()
    seg = d / "sherpa-onnx-pyannote-segmentation-3-0" / "model.int8.onnx"
    emb = d / "campplus_zh_en_common_advanced.onnx"
    if not seg.exists():
        arc = d / "segmentation.tar.bz2"
        with_retries(lambda: _download(SEG_URL, arc), "the speaker-turn model (1.5 MB, first time only)",
                     log, is_cancelled)
        with tarfile.open(arc) as t:
            t.extractall(d, filter="data")
        arc.unlink(missing_ok=True)
    if not emb.exists():
        with_retries(lambda: _download(EMB_URL, emb), "the voice model (28 MB, first time only)",
                     log, is_cancelled)
    return str(seg), str(emb)


class SpeakerFinder:
    """Loads the two small models once and keeps them."""

    def __init__(self, log: Callable[[str], None] = print):
        self.log = log
        self._diar = None
        self._emb = None
        self._key = None

    def _load(self, threads: int, num_speakers: int, is_cancelled):
        import sherpa_onnx
        seg, emb = fetch_models(self.log, is_cancelled)
        key = (threads, num_speakers)
        if self._key != key:
            cfg = sherpa_onnx.OfflineSpeakerDiarizationConfig(
                segmentation=sherpa_onnx.OfflineSpeakerSegmentationModelConfig(
                    pyannote=sherpa_onnx.OfflineSpeakerSegmentationPyannoteModelConfig(model=seg),
                    num_threads=threads),
                embedding=sherpa_onnx.SpeakerEmbeddingExtractorConfig(model=emb, num_threads=threads),
                clustering=sherpa_onnx.FastClusteringConfig(num_clusters=num_speakers if num_speakers > 0 else -1,
                                                            threshold=0.5),
                min_duration_on=0.3, min_duration_off=0.5)
            if not cfg.validate():
                raise RuntimeError("speaker models are incomplete")
            self._diar = sherpa_onnx.OfflineSpeakerDiarization(cfg)
            self._emb = sherpa_onnx.SpeakerEmbeddingExtractor(
                sherpa_onnx.SpeakerEmbeddingExtractorConfig(model=emb, num_threads=threads))
            self._key = key

    def find(self, samples, threads: int = 4, num_speakers: int = -1, is_cancelled=lambda: False,
             on_progress: Callable[[float], None] | None = None) -> list[tuple[float, float, int]]:
        """Speech turns as (start, end, speaker index), sorted by time."""
        self._load(threads, num_speakers, is_cancelled)
        if is_cancelled():
            raise Cancelled()
        # No progress callback: sherpa-onnx calls it from a native thread, which can crash Python.
        res = self._diar.process(np.ascontiguousarray(samples, dtype=np.float32))
        if is_cancelled():
            raise Cancelled()
        return [(round(s.start, 2), round(s.end, 2), int(s.speaker)) for s in res.sort_by_start_time()]

    def voiceprint(self, samples, spans: list[tuple[float, float]]) -> list[float] | None:
        """One normalised voiceprint from up to ~45 s of a person's longest turns."""
        if self._emb is None:
            return None
        spans = sorted(spans, key=lambda x: x[0] - x[1])       # longest first
        vecs, total = [], 0.0
        for s, e in spans:
            if e - s < 1.0:
                continue
            st = self._emb.create_stream()
            st.accept_waveform(SR, np.ascontiguousarray(samples[int(s * SR):int(e * SR)], dtype=np.float32))
            st.input_finished()
            v = np.array(self._emb.compute(st), dtype=np.float32)
            vecs.append(v / (np.linalg.norm(v) or 1))
            total += e - s
            if total > 45 or len(vecs) >= 8:
                break
        if not vecs:
            return None
        m = np.mean(vecs, axis=0)
        return [round(float(x), 5) for x in m / (np.linalg.norm(m) or 1)]


# ---------------------------------------------------------------- turning turns into lines
def _speaker_at(turns, t: float) -> int | None:
    best, gap = None, 1e9
    for s, e, k in turns:
        if s <= t <= e:
            return k
        d = min(abs(t - s), abs(t - e))
        if d < gap:
            best, gap = k, d
    return best if gap < 1.5 else None


_STOPS = (".", "?", "!", "…")


def _runs(words, turns):
    """[(voice, [word, …]), …]: stretches of words by one voice, in order."""
    ks = [_speaker_at(turns, (w[0] + w[1]) / 2) for w in words]
    for i in range(1, len(ks)):
        ks[i] = ks[i - 1] if ks[i] is None else ks[i]          # a short gap: stay with the voice we had
    first = next((k for k in ks if k is not None), None)
    ks = [first if k is None else k for k in ks]
    n = len(words)
    for i in range(1, n - 1):                                  # a flicker inside someone's sentence is not a new voice
        if ks[i - 1] == ks[i + 1] != ks[i] and words[i][1] - words[i][0] < 0.3 and not words[i - 1][2].rstrip().endswith(_STOPS):
            ks[i] = ks[i - 1]
    ends = [w[2].rstrip().endswith(_STOPS) for w in words]
    for i in range(1, n):                                      # turns change at the end of a sentence, not one word off
        if ks[i] == ks[i - 1] or ends[i - 1]:
            continue
        if ends[i] and i + 1 < n and ks[i + 1] == ks[i] and words[i][0] - words[i - 1][1] < 0.3:
            ks[i] = ks[i - 1]                                  # "…kelas | tiga. Benangnya" -> "…kelas tiga. | Benangnya"
        elif i > 1 and ends[i - 2] and ks[i - 2] == ks[i - 1] and words[i][0] - words[i - 1][1] < 0.3:
            ks[i - 1] = ks[i]                                  # "…tiga. Benangnya | dulu" -> "…tiga. | Benangnya dulu"
    out = []
    for w, k in zip(words, ks):
        if out and out[-1][0] == k:
            out[-1][1].append(w)
        else:
            out.append((k, [w]))
    return out


def label_lines(segments: list[dict], turns: list[tuple[float, float, int]], known: dict[int, int] | None = None):
    """Give every transcript line a speaker; split a Whisper segment where the voice changes.

    Returns (lines, order) where lines = [(start, "Speaker N" or None, text)] and order maps
    the detector's speaker index to N (numbered by first appearance).
    """
    order: dict[int, int] = dict(known or {})

    def name(k):
        if k is None:
            return None
        if k not in order:
            order[k] = max(order.values(), default=0) + 1
        return f"Speaker {order[k]}"

    lines = []
    for seg in segments:
        words = seg.get("words") or []
        if not words or not turns:
            mid = (seg["start"] + seg["end"]) / 2
            lines.append((seg["start"], name(_speaker_at(turns, mid)) if turns else None, seg["text"]))
            continue
        for k, part in _runs(words, turns):
            text = "".join(w[2] for w in part).strip()
            if text:
                lines.append((part[0][0], name(k), text))
    # merge consecutive lines from the same person that start within the same second
    merged = []
    for s, spk, t in lines:
        if merged and merged[-1][1] == spk and int(merged[-1][0]) == int(s):
            merged[-1] = (merged[-1][0], spk, merged[-1][2] + " " + t)
        else:
            merged.append((s, spk, t))
    return merged, order


def relabel_markdown(md: str, result: dict) -> str:
    """The voices of a finished result, put on a transcript whose words must stay as they are."""
    import transcript
    order: dict[int, int] = {}
    voices = result.get("voices") or {}

    def name(k):
        lab = f"Speaker {order.setdefault(k, max(order.values(), default=0) + 1)}"
        return (voices.get(lab) or {}).get("confirmed") or lab
    d = transcript.parse(md)
    seen = result.get("order")
    if seen:                                                   # the numbers the voices were given in the result
        order.update({int(k): v for k, v in seen.items()})
    transcript.relabel(d, result.get("segments"), [tuple(t) for t in result.get("turns") or []], _speaker_at, name)
    return transcript.serialize(d)


def voices_summary(finder: SpeakerFinder | None, samples, turns, order, with_prints: bool) -> dict:
    """Per detected voice: total speaking time, a sample to listen to, optionally a voiceprint."""
    out = {}
    for k, n in sorted(order.items(), key=lambda x: x[1]):
        spans = [(s, e) for s, e, kk in turns if kk == k]
        longest = max(spans, key=lambda x: x[1] - x[0]) if spans else (0, 0)
        v = {"seconds": round(sum(e - s for s, e in spans), 1), "sample": [longest[0], longest[1]]}
        if with_prints and finder is not None:
            v["print"] = finder.voiceprint(samples, spans)
        out[f"Speaker {n}"] = v
    return out


# ---------------------------------------------------------------- voice library
class VoiceLibrary:
    """rangnge-voices.json in a project folder: name -> a few voiceprints from different recordings."""

    def __init__(self, root: Path):
        self.file = Path(root) / VOICES_FILE
        d = read_json(self.file)
        if not isinstance(d, dict):
            keep_unreadable(self.file)
            d = {}
        self.people: dict[str, dict] = d.get("people", {})

    def save(self):
        write_json(self.file, {"app": "Rangnge", "kind": "voice library",
                               "note": "Voiceprints are biometric data. Keep only with the speakers' consent.",
                               "updated": now_iso(), "people": self.people})

    def match(self, vp) -> list[tuple[str, float]]:
        if not vp:
            return []
        v = np.array(vp, dtype=np.float32)
        scores = []
        for name, p in self.people.items():
            best = max((float(np.dot(v, np.array(x, dtype=np.float32))) for x in p.get("prints", [])), default=-1)
            scores.append((name, round(best, 3)))
        return sorted(scores, key=lambda x: -x[1])

    def add(self, name: str, vp, source: str = ""):
        if not vp:
            return
        p = self.people.setdefault(name, {"prints": [], "sources": []})
        p["prints"] = (p["prints"] + [vp])[-6:]             # a few recordings is enough
        p["sources"] = (p.get("sources", []) + [source])[-6:]
        p["updated"] = now_iso()
        self.save()

    def forget(self, name: str):
        if self.people.pop(name, None) is not None:
            self.save()


def suggest(voices: dict, library: VoiceLibrary | None) -> dict:
    """Add {"suggestion": [name, score, "strong"|"maybe"]} to each detected voice."""
    if not library or not library.people:
        return voices
    taken = set()
    ranked = []
    for label_, v in voices.items():
        for name, sc in library.match(v.get("print")):
            ranked.append((sc, label_, name))
    for sc, label_, name in sorted(ranked, reverse=True):     # best pairs first, one person per voice
        v = voices[label_]
        if "suggestion" in v or name in taken or sc < MAYBE:
            continue
        v["suggestion"] = [name, sc, "strong" if sc >= STRONG else "maybe"]
        taken.add(name)
    return voices
