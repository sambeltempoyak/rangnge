"""Audio player built on the same decoder used for transcription (PyAV/FFmpeg),
so anything Transkrip can transcribe it can also play: wav, mp3, m4a, ogg, flac, mp4 ...

Sound goes out through PortAudio (the `sounddevice` package). Speed changes use FFmpeg's
`atempo` filter, which keeps voices at their normal pitch.
"""
from __future__ import annotations

import threading
import time
from collections import deque
from fractions import Fraction

import numpy as np
from PySide6.QtCore import QObject, Signal

SR = 24000          # playback sample rate (plenty for speech)
BLOCK = 4096


class AudioEngine(QObject):
    ready = Signal(str, float)        # path, duration (s) - playable from now on
    loaded = Signal(str, float)       # path, exact duration once fully decoded
    failed = Signal(str, str)         # path, message

    def __init__(self):
        super().__init__()
        self.error = ""
        try:
            import sounddevice as sd
            self.sd = sd
        except Exception as e:      # no audio library / no sound device
            self.sd = None
            self.error = str(e)
        self.lock = threading.Lock()
        self.path = None
        self.pcm = np.zeros(0, np.int16)
        self.decoded = 0
        self.decode_done = True
        self.known_duration = 0.0
        self._load_gen = 0
        self._reset_play_state()
        self.playing = False
        self.ended = False
        self.stream = None
        self.feeder = None

    @property
    def available(self) -> bool:
        return self.sd is not None

    def _reset_play_state(self):
        self.buf = deque()
        self.buf_len = 0
        self.src_pos = 0
        self.play_pos = 0.0
        self.rate = getattr(self, "rate", 1.0)
        self._seek_gen = getattr(self, "_seek_gen", 0) + 1
        self.src_exhausted = False

    # ------------------------------------------------------------------ loading
    def load(self, path):
        self.pause()
        self._load_gen += 1
        gen = self._load_gen
        with self.lock:
            self.path = str(path)
            self.pcm = np.zeros(0, np.int16)
            self.decoded = 0
            self.decode_done = False
            self.known_duration = 0.0
            self._reset_play_state()
            self.ended = False
        threading.Thread(target=self._decode, args=(str(path), gen), daemon=True).start()

    def unload(self):
        self.pause()
        self._load_gen += 1
        with self.lock:
            self.path = None
            self.pcm = np.zeros(0, np.int16)
            self.decoded = 0
            self.decode_done = True
            self._reset_play_state()

    def _decode(self, path, gen):
        import av
        try:
            with av.open(path) as c:
                st = c.streams.audio[0]
                dur = (c.duration / 1_000_000) if c.duration else 0.0
                if not dur and st.duration and st.time_base:
                    dur = float(st.duration * st.time_base)
                buf = np.zeros(int(dur * SR) + SR * 2 if dur else SR * 600, np.int16)
                pos = 0
                announced = False
                rs = av.AudioResampler(format="s16", layout="mono", rate=SR)

                def put(frames):
                    nonlocal buf, pos
                    for f in frames:
                        a = f.to_ndarray().reshape(-1)
                        if pos + len(a) > len(buf):
                            buf = np.concatenate([buf, np.zeros(max(len(a), SR * 300), np.int16)])
                            with self.lock:
                                self.pcm = buf
                        buf[pos:pos + len(a)] = a
                        pos += len(a)

                with self.lock:
                    self.pcm = buf
                    self.known_duration = dur
                for frame in c.decode(st):
                    if gen != self._load_gen:
                        return
                    put(rs.resample(frame))
                    self.decoded = pos
                    if not announced and pos > SR:
                        announced = True
                        self.ready.emit(path, dur or pos / SR)
                put(rs.resample(None))
            if gen != self._load_gen:
                return
            with self.lock:
                self.pcm = buf[:pos]
                self.decoded = pos
                self.decode_done = True
                self.known_duration = pos / SR
            if not announced:
                self.ready.emit(path, pos / SR)
            self.loaded.emit(path, pos / SR)
        except Exception as e:
            if gen == self._load_gen:
                self.decode_done = True
                self.failed.emit(path, f"{type(e).__name__}: {e}")

    # ------------------------------------------------------------------ info
    def duration(self) -> float:
        return self.known_duration or self.decoded / SR

    def position(self) -> float:
        return self.play_pos / SR

    # ------------------------------------------------------------------ control
    def play(self):
        if not self.available or self.path is None or self.playing:
            return
        if self.decode_done and self.play_pos >= self.decoded - SR // 10:
            self.seek(0)
        self.ended = False
        self.playing = True
        try:
            self.stream = self.sd.OutputStream(samplerate=SR, channels=1, dtype="int16",
                                               blocksize=1024, callback=self._callback)
            self.stream.start()
        except Exception as e:
            self.playing = False
            self.stream = None
            self.error = str(e)
            self.failed.emit(self.path or "", f"Could not open the sound device: {e}")
            return
        self.feeder = threading.Thread(target=self._feed, daemon=True)
        self.feeder.start()

    def pause(self):
        if not self.playing:
            return
        self.playing = False
        if self.stream is not None:
            try:
                self.stream.stop()
                self.stream.close()
            except Exception:
                pass
            self.stream = None
        if self.feeder is not None:
            self.feeder.join(timeout=1)
            self.feeder = None
        self.seek(self.position())      # drop audio that was prepared but not heard

    def toggle(self):
        self.pause() if self.playing else self.play()

    def seek(self, sec: float):
        with self.lock:
            limit = max(0, (self.decoded if self.decode_done else len(self.pcm)) - 1)
            pos = int(min(max(0.0, sec) * SR, limit))
            self._seek_gen += 1
            self.buf.clear()
            self.buf_len = 0
            self.src_pos = pos
            self.play_pos = float(pos)
            self.src_exhausted = False
            self.ended = False

    def set_rate(self, rate: float):
        with self.lock:
            self.rate = float(rate)
        self.seek(self.position())

    # ------------------------------------------------------------------ threads
    def _callback(self, outdata, frames, _time, _status):
        out = outdata[:, 0]
        filled = 0
        with self.lock:
            while filled < frames and self.buf:
                chunk = self.buf[0]
                n = min(frames - filled, len(chunk))
                out[filled:filled + n] = chunk[:n]
                if n == len(chunk):
                    self.buf.popleft()
                else:
                    self.buf[0] = chunk[n:]
                filled += n
            self.buf_len -= filled
            self.play_pos += filled * self.rate
            if filled == 0 and self.src_exhausted:
                self.ended = True
        if filled < frames:
            out[filled:] = 0

    def _feed(self):
        graph, key, pts = None, None, 0
        while self.playing:
            with self.lock:
                need = self.buf_len < SR // 2
                gen, start, rate = self._seek_gen, self.src_pos, self.rate
                pcm, avail, done = self.pcm, self.decoded, self.decode_done
            if not need:
                time.sleep(0.01)
                continue
            if (gen, rate) != key:
                graph, key, pts = (_make_tempo(rate) if abs(rate - 1) > 1e-3 else None), (gen, rate), 0
            if start >= avail:
                if done:
                    with self.lock:
                        if gen == self._seek_gen:
                            self.src_exhausted = True
                time.sleep(0.02)        # still decoding, or finished
                continue
            block = pcm[start:min(start + BLOCK, avail)]
            if abs(rate - 1) <= 1e-3:
                out = block.copy()
            elif graph is not None:
                out = _stretch(graph, block, pts)
            else:                        # fallback: simple resample (changes pitch)
                n = max(1, int(len(block) / rate))
                out = np.interp(np.linspace(0, len(block) - 1, n), np.arange(len(block)), block).astype(np.int16)
            pts += len(block)
            with self.lock:
                if gen == self._seek_gen and rate == self.rate:
                    self.src_pos = start + len(block)
                    if len(out):
                        self.buf.append(out)
                        self.buf_len += len(out)


def _make_tempo(rate):
    try:
        import av
        g = av.filter.Graph()
        src = g.add_abuffer(format="s16", sample_rate=SR, layout="mono", time_base=Fraction(1, SR))
        tempo = g.add("atempo", f"{rate:.3f}")
        sink = g.add("abuffersink")
        src.link_to(tempo)
        tempo.link_to(sink)
        g.configure()
        return g
    except Exception:
        return None


def _stretch(graph, block, pts):
    import av
    f = av.AudioFrame.from_ndarray(np.ascontiguousarray(block).reshape(1, -1), format="s16", layout="mono")
    f.sample_rate = SR
    f.pts = pts
    f.time_base = Fraction(1, SR)
    graph.push(f)
    outs = []
    while True:
        try:
            o = graph.pull()
        except (av.error.BlockingIOError, av.error.EOFError, BlockingIOError):
            break
        outs.append(o.to_ndarray().reshape(-1))
    return np.concatenate(outs) if outs else np.zeros(0, np.int16)
