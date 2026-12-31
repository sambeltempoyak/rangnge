# Rangnge

*Rangnge* is Laboya (West Sumba) for **to hear** — *Kamus Budaya Hodana: Laboya – Indonesia* (2025), p. 120,
compiled by Sokola colleagues with the Hodana community.

Transcription for field research in Indonesian and local languages, with the speakers kept apart.
Successor of Transkrip 1.2.

| Part | What it is |
|---|---|
| [`desktop/`](desktop) | Windows app: offline Whisper, automatic speakers, opt-in voice library, engine mode for shared folders, own-key OpenAI option |
| [`web/`](web) | Web app (installable PWA): recordings in your own Google Drive, correcting, speakers, sending work to a laptop engine or to your own paid service |
| [`docs/`](docs) | [Google setup](docs/GOOGLE-SETUP.md) · [file protocol](docs/ENGINE-PROTOCOL.md) · [design brief](docs/DESIGN.md) · [audit, Dec 2026](docs/AUDIT-2026-12.md) · [changes](CHANGELOG.md) |

## Install the Windows app
1. Download the newest `Rangnge-…-windows.zip` from [Releases](https://github.com/sambeltempoyak/rangnge/releases/latest).
2. Unzip it, open the `Rangnge` folder, read **READ ME FIRST.txt**, then double-click **Install Rangnge.bat**.
3. Rangnge appears on the desktop and in the Start menu. It reuses Transkrip's downloaded speech model.
4. To remove the old Transkrip: double-click **Uninstall old Transkrip.bat** (same folder).
5. To remove Rangnge later: Windows Settings → Apps → Rangnge → Uninstall
   (recordings, transcripts and project files are never deleted).

## Who does the listening
- **This computer** — free, private, offline (Whisper large-v3-turbo + sherpa-onnx speaker models).
- **Rangnge engine** — a laptop that transcribes for others. Its owner presses *Sync orders*; the engine
  downloads only the ordered files into a temporary cache, transcribes, sends the result back, and deletes
  the cache an hour later. New people need the owner's yes once. When the transcript is back, the web app
  ends the engine's access to those files. Nothing runs in the background.
- **Your own key** — your own OpenAI account; the key stays on your device and you pay OpenAI directly.

## Privacy
There is no Rangnge server. Recordings, transcripts and settings are files in the user's own Drive folder
or computer. Voiceprints (biometric data) are only kept when a project switches the voice library on.
No recordings or transcripts are ever stored in this repository.

## Working on it
No build step for the web app: `python3 -m http.server 8000 -d web`, then <http://localhost:8000/?demo>.
```
node --test tests/web/unit.test.mjs            # logic, languages, offline list
node --test tests/web/browser.test.mjs         # the real app on a pretend Google Drive (needs Playwright)
cd desktop && python -m pytest -q tests        # engine, window (off screen), logic shared with the web app
```
`tests/shared/` holds one made-up conversation that both apps must handle identically. Pushing to `main`
publishes the web app and a Windows release named after `desktop/installer/VERSION.txt`.
