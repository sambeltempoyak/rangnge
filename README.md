# Rangnge

*Rangnge* is Laboya (West Sumba) for **to hear** — *Kamus Budaya Hodana: Laboya – Indonesia* (2025), p. 120,
compiled by Sokola colleagues with the Hodana community.

Transcription for field research in Indonesian and local languages, with the speakers kept apart.
Successor of Transkrip 1.2.

| Part | What it is |
|---|---|
| [`desktop/`](desktop) | Windows app: offline Whisper, automatic speakers, opt-in voice library, engine mode for shared folders, own-key OpenAI option |
| [`web/`](web) | Web app (installable PWA): recordings in your own Google Drive, correcting, speakers, sending work to a laptop engine or to your own paid service |
| [`docs/`](docs) | [Google setup](docs/GOOGLE-SETUP.md) · [file protocol](docs/ENGINE-PROTOCOL.md) · [design brief](docs/DESIGN.md) |

## Install the Windows app
1. Download [`Rangnge-2.0-windows.zip`](https://github.com/sambeltempoyak/rangnge/releases/download/v2.0/Rangnge-2.0-windows.zip).
2. Unzip it, open the `Rangnge` folder, read **READ ME FIRST.txt**, then double-click **Install Rangnge.bat**.
3. Rangnge appears on the desktop and in the Start menu. It reuses Transkrip's downloaded speech model.
4. To remove the old Transkrip: double-click **Uninstall old Transkrip.bat** (same folder).
5. To remove Rangnge later: Windows Settings → Apps → Rangnge → Uninstall
   (recordings, transcripts and project files are never deleted).

## Who does the listening
- **This computer** — free, private, offline (Whisper large-v3-turbo + sherpa-onnx speaker models).
- **Rangnge engine** — a laptop that transcribes for others. Its owner presses *Sync orders*; the engine
  downloads only the ordered files into a temporary cache, transcribes, sends the result back, and deletes
  the cache an hour later. Nothing runs in the background.
- **Your own key** — your own OpenAI account; the key stays on your device and you pay OpenAI directly.

## Privacy
There is no Rangnge server. Recordings, transcripts and settings are files in the user's own Drive folder
or computer. Voiceprints (biometric data) are only kept when a project switches the voice library on.
No recordings or transcripts are ever stored in this repository.
