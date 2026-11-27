"""Bring-your-own-key engine: the user's own OpenAI account does the listening.

- The key is kept in Windows Credential Manager (via `keyring`), never in a project file.
- Audio goes straight from this computer to OpenAI; Rangnge's author never sees it or the bill.
- Speaker detection still runs on this computer afterwards (it is small and free).

OpenAI accepts at most 25 MB per request, so the recording is cut at pauses into pieces of
about ten minutes (16 kHz mono WAV, ~19 MB each) and the times are joined back together.
"""
from __future__ import annotations

import io
import json
import time
import urllib.error
import urllib.request
import uuid
import wave

import numpy as np

from core import SR, Cancelled, fmt_ts, speech_chunks

SERVICE = "Rangnge"
PROVIDERS = [("OpenAI (whisper-1, your own key)", "openai")]
PIECE_S = 600


def get_key(provider: str) -> str:
    try:
        import keyring
        return keyring.get_password(SERVICE, provider) or ""
    except Exception:
        return ""


def set_key(provider: str, key: str) -> bool:
    try:
        import keyring
        if key:
            keyring.set_password(SERVICE, provider, key)
        else:
            try:
                keyring.delete_password(SERVICE, provider)
            except Exception:
                pass
        return True
    except Exception:
        return False


def _wav_bytes(samples) -> bytes:
    pcm = (np.clip(samples, -1, 1) * 32767).astype("<i2").tobytes()
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm)
    return buf.getvalue()


def _pieces(samples) -> list[tuple[int, int]]:
    """Group speech regions into pieces of at most ~10 minutes, cut at pauses."""
    regions = speech_chunks(samples, SR, max_len_s=28.0)
    out: list[tuple[int, int]] = []
    for a, b in regions:
        if out and b - out[-1][0] <= PIECE_S * SR:
            out[-1] = (out[-1][0], b)
        else:
            out.append((a, b))
    return out


def _multipart(fields: list[tuple[str, str]], file_bytes: bytes):
    boundary = "rangnge" + uuid.uuid4().hex
    body = io.BytesIO()
    for k, v in fields:
        body.write(f"--{boundary}\r\nContent-Disposition: form-data; name=\"{k}\"\r\n\r\n{v}\r\n".encode())
    body.write(f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"piece.wav\"\r\n"
               "Content-Type: audio/wav\r\n\r\n".encode())
    body.write(file_bytes)
    body.write(f"\r\n--{boundary}--\r\n".encode())
    return body.getvalue(), f"multipart/form-data; boundary={boundary}"


def openai_transcribe(samples, key: str, lang: str, prompt: str, on_progress, is_cancelled, log):
    if not key:
        raise RuntimeError("No OpenAI key saved. Add your own key in Settings → Engine.")
    pieces = _pieces(samples)
    duration = len(samples) / SR or 1.0
    out = []
    for i, (a, b) in enumerate(pieces, 1):
        if is_cancelled():
            raise Cancelled()
        log(f"Sending part {i} of {len(pieces)} to OpenAI ({fmt_ts(a / SR)}–{fmt_ts(b / SR)})…")
        fields = [("model", "whisper-1"), ("response_format", "verbose_json"),
                  ("timestamp_granularities[]", "segment"), ("timestamp_granularities[]", "word")]
        if lang and lang != "auto":
            fields.append(("language", lang))
        if prompt:
            fields.append(("prompt", prompt[:800]))
        data, ctype = _multipart(fields, _wav_bytes(samples[a:b]))
        req = urllib.request.Request("https://api.openai.com/v1/audio/transcriptions", data=data,
                                     headers={"Authorization": f"Bearer {key}", "Content-Type": ctype})
        for attempt in range(3):
            try:
                with urllib.request.urlopen(req, timeout=600) as r:
                    res = json.loads(r.read().decode("utf-8"))
                break
            except urllib.error.HTTPError as e:
                msg = e.read().decode("utf-8", "replace")[:300]
                if e.code in (401, 403):
                    raise RuntimeError("OpenAI did not accept the key (check it in Settings → Engine).") from e
                if e.code == 429 and attempt < 2:
                    time.sleep(20)
                    continue
                raise RuntimeError(f"OpenAI said {e.code}: {msg}") from e
        off = a / SR
        words = [[round(off + w["start"], 2), round(off + w["end"], 2), " " + w["word"], 1.0]
                 for w in res.get("words", [])]
        for s in res.get("segments", []):
            ss, se = off + s["start"], off + s["end"]
            seg = {"start": round(ss, 2), "end": round(se, 2), "text": s.get("text", "").strip(),
                   "avg_logprob": round(s.get("avg_logprob", 0), 3),
                   "no_speech_prob": round(s.get("no_speech_prob", 0), 3),
                   "words": [w for w in words if ss - 0.05 <= w[0] < se]}
            out.append(seg)
            on_progress(min(1.0, se / duration), f"[{fmt_ts(ss)}] {seg['text']}", se)
    return out, {"model": "whisper-1", "device": "openai", "engine": "OpenAI (user's own key)",
                 "language": lang, "duration": duration}
