"""Builds dist/Rangnge/Rangnge.exe with PyInstaller.

Used both by BUILD.bat on a laptop and by GitHub Actions (.github/workflows/windows.yml).
Pass --no-shortcut on build machines.
"""
import importlib.util
import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
os.chdir(HERE)

args = [
    sys.executable, "-m", "PyInstaller", "app/Rangnge.py",
    "--name", "Rangnge", "--windowed", "--noconfirm", "--clean",
    "--icon", "assets/rangnge.ico",
    "--add-data", f"assets{os.pathsep}assets",
    "--paths", "app",
    "--hidden-import", "gui", "--hidden-import", "core", "--hidden-import", "player",
    "--hidden-import", "monitor", "--hidden-import", "speakers", "--hidden-import", "gdrive",
    "--hidden-import", "orders", "--hidden-import", "engine_view",
    "--hidden-import", "cloud",
    "--collect-all", "sounddevice",
    "--hidden-import", "psutil",
    "--collect-submodules", "keyring",
    "--exclude-module", "PySide6.QtMultimedia", "--exclude-module", "PySide6.QtWebEngineCore",
    "--collect-all", "faster_whisper",
    "--collect-all", "ctranslate2",
    "--collect-all", "av",
    "--collect-all", "onnxruntime",
    "--collect-all", "sherpa_onnx",
    "--collect-data", "tokenizers",
    "--exclude-module", "torch", "--exclude-module", "tkinter", "--exclude-module", "matplotlib",
]

if importlib.util.find_spec("_sounddevice_data"):
    args += ["--collect-all", "_sounddevice_data"]      # the PortAudio sound library on Windows

for mod in ("openvino", "openvino_genai", "openvino_tokenizers"):
    if importlib.util.find_spec(mod):
        args += ["--collect-all", mod]
        print(f"  + including {mod} (Intel Arc / NPU support)")
    else:
        print(f"  - {mod} not installed: Intel Arc / NPU option will fall back to CPU")

print("\nRunning PyInstaller ...\n")
subprocess.check_call(args)

exe = HERE / "dist" / "Rangnge" / "Rangnge.exe"
if not exe.exists():
    sys.exit("Build finished but Rangnge.exe was not found.")

# installer files travel inside the app folder
import shutil
for f in (HERE / "installer").iterdir():
    shutil.copy2(f, exe.parent / f.name)

if os.name == "nt" and "--no-shortcut" not in sys.argv:
    try:
        subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
                        str(exe.parent / "install.ps1"), "-Quiet"], check=True)
    except Exception as e:
        print(f"\n(Could not install shortcuts: {e})")

print(f"\nDONE. Your program is here:\n  {exe}\n")
