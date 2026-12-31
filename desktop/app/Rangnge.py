"""Rangnge (Laboya: "to hear") - offline transcription with speakers. Entry point."""
import multiprocessing
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ.setdefault("HF_HUB_DISABLE_PROGRESS_BARS", "1")
os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
os.environ.setdefault("HF_HUB_DOWNLOAD_TIMEOUT", "60")
os.environ.setdefault("HF_HUB_ETAG_TIMEOUT", "30")
os.environ.setdefault("KMP_DUPLICATE_LIB_OK", "TRUE")

try:
    # Load the speech-detection runtime first: sherpa-onnx ships its own copy of the same
    # library, and on Windows the first one loaded wins. The newer one serves both.
    import onnxruntime  # noqa: F401
except Exception:
    pass


def selftest_full(out):
    """CI check on a real Windows machine: VAD (onnxruntime) + speaker detection (sherpa-onnx)."""
    import numpy as np
    from core import decode, speech_chunks
    from speakers import SpeakerFinder, label_lines
    wav = sys.argv[sys.argv.index("--selftest-full") + 1]
    samples = decode(wav)
    chunks = speech_chunks(samples)
    finder = SpeakerFinder(print)
    turns = finder.find(samples, threads=2)
    k = len({t[2] for t in turns})
    vp = finder.voiceprint(samples, [(t[0], t[1]) for t in turns if t[2] == turns[0][2]])
    segs = [{"start": s, "end": e, "text": "x", "words": []} for s, e, _ in turns]
    lines, order = label_lines(segs, turns)
    out.write(f"FULL OK: {len(samples) / 16000:.1f}s audio, {len(chunks)} speech chunks, "
              f"{len(turns)} turns, {k} speakers, voiceprint {len(vp or [])} numbers, {len(lines)} lines\n")


if __name__ == "__main__":
    multiprocessing.freeze_support()
    # A windowed .exe has no console; send output to a log file so nothing crashes on print()
    if sys.stdout is None or sys.stderr is None:
        from core import app_data_dir
        log = open(app_data_dir() / "rangnge.log", "a", encoding="utf-8", buffering=1)
        sys.stdout = sys.stdout or log
        sys.stderr = sys.stderr or log
    if "--selftest-full" in sys.argv:
        from core import app_data_dir
        with open(app_data_dir() / "selftest.txt", "a", encoding="utf-8") as fh:
            try:
                selftest_full(fh)
            except Exception as e:
                import traceback
                fh.write("FULL FAILED: " + traceback.format_exc())
                sys.exit(1)
        sys.exit(0)
    if "--selftest" in sys.argv:   # checks the speech parts load inside the packaged app
        import numpy as np
        import ctranslate2
        import faster_whisper
        from core import app_data_dir, speech_chunks
        speech_chunks(np.zeros(16000 * 3, dtype="float32"))
        import psutil
        import player
        import monitor
        import sherpa_onnx
        import keyring
        import speakers, cloud, gdrive, orders, transcript, exports, engine_view
        try:
            import sounddevice
            snd = "sound OK"
        except Exception as e:
            snd = f"sound library missing: {e}"
        (app_data_dir() / "selftest.txt").write_text(
            f"OK faster-whisper {faster_whisper.__version__}, ctranslate2 {ctranslate2.__version__}, "
            f"sherpa-onnx {sherpa_onnx.__version__}, {snd}\n")
        sys.exit(0)
    from gui import main
    main()
