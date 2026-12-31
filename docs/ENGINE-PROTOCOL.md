# How the web app and a laptop engine talk (files only, no server)

Everything lives in one Google Drive folder (the *project folder*). The web app may only see files
it created itself or that the person picked (`drive.file`), so **the web app creates every shared
file first, and the laptop engine only ever rewrites the contents of existing files, in place**
(open → truncate → write; never write-to-temp-then-rename, which would make a new Drive file).

```
Project folder/
  rangnge-project.json            settings: glossary, vocabulary, speaker profiles, voice-library switch
  rangnge-voices.json             voice library (only if switched on; created by the web app)
  wawancara.m4a                   uploaded by the web app
  wawancara.rangnge.json          request, status and machine results
  wawancara.transcript.md         the transcript people read and correct
  .rangnge/backups/               made by the desktop app only
```

## How an order travels (version 2)
1. **Web app** (the person's own account) creates, in their folder: the transcript placeholder and
   `X.rangnge.json` with an `order`, sets Drive file properties `rangnge_engine=<engine account>` and
   `rangnge_state=queued` on it, and shares **only these files** with the engine account: the audio and
   the project file (reader), the transcript and the order file (writer), the voice library if switched on.
   Sharing comes first; the properties are the last step, so an order that is flagged can always be opened.
2. **Engine** (Rangnge desktop, only when the owner presses *Sync orders*) searches Drive for
   `rangnge_engine = me and rangnge_state = queued`, checks each order (see *What the engine believes*), downloads each order into
   `%LOCALAPPDATA%\Rangnge\Engine cache\<user>\<recording> (<id>)\`, writes
   `status: downloaded` + a history line, and sets `rangnge_state=downloaded`.
3. **Engine** transcribes and finds speakers offline.
4. **Engine** sends back (button, or automatically right after transcribing when online and not on a
   metered connection): rewrites the transcript and the order file *in place* (`status: done`, `result`,
   history), and as the very last step sets `rangnge_state=done`. It never creates files, so it uses no storage of its own.
   If the person re-sent meanwhile (a new `order.id`) or cancelled, the old result is not sent.
   When a recording cannot be transcribed: `status: { "state": "failed", "message": "…in plain words…" }`
   and `rangnge_state=failed`, at the next moment the engine is online.
5. **Engine** deletes the cache folder one hour after sending (or at once with *Clear cache*).
   `engine-orders.json` keeps only the history (who, which file, size, length, times, flags).
6. **Web app** sees `done` when the page is opened again or *Check now* is pressed (never in the
   background), and ends the engine account's access to the files of that order.

## Drive properties on X.rangnge.json
| Property | Written by | Values |
|---|---|---|
| `rangnge_engine` | web app | the engine's Google account |
| `rangnge_state` | both | `queued` → `downloaded` → `done` or `failed`; `cancelled` by the person |
| `rangnge_empty` | both | `1` while the transcript is only a placeholder, `0` once it holds words |

The web app shows the state of every recording from these properties alone, so opening a folder takes one
request, however many recordings it has.

## What the engine believes (since 2.1)
An order is a file somebody wrote, and the engine account can open far more than that person can. So:
- The sender is the Google account that **owns** the order file, not the name written inside it.
- The first order from an account waits for the owner's *Accept*.
- The recording, transcript, project file and voice library must belong to the same account (or the same
  shared drive). If not, the owner is asked, every time.
- The engine only ever writes to a file named `….transcript.md` and to the order file itself, and only
  reads files that are sound. Anything else is refused, and no answer can change that.

## Mode `speakers`
The words stay exactly as they are, hand corrections included; only the names of the voices are set. The
engine applies them to the newest text at the moment of sending. `result.order` maps the detector's voice
numbers to *Speaker N*.

## X.rangnge.json (version 2)
```json
{
  "app": "Rangnge", "version": 2, "source": "wawancara.m4a",
  "order": { "id": "uuid", "engine": "rezaarlianda@sokola.org", "mode": "full",
             "by": { "name": "Berta", "email": "berta@…" }, "language": "id", "speakers": "auto",
             "description": "FGD in Hodana about land", "recorded": "2026-11-20", "folder": "Rangnge",
             "audio": { "id": "…", "name": "wawancara.m4a", "size": 48211000, "mimeType": "audio/mp4" },
             "transcript_id": "…", "project_id": "…", "voices_id": null, "created": "…" },
  "status":  { "state": "queued | downloaded | done | failed | cancelled", "message": "only when failed, "engine": "PARADISAEA", "updated": "…" },
  "history": [ { "at": "…", "what": "uploaded", "by": "berta@…" },
               { "at": "…", "what": "ordered from laptop Ejak", "by": "berta@…" },
               { "at": "…", "what": "downloaded to the engine", "by": "Rangnge engine (PARADISAEA)" },
               { "at": "…", "what": "transcribed", "by": "…" }, { "at": "…", "what": "sent back to the user's Drive", "by": "…" },
               { "at": "…", "what": "voices named", "by": "berta@…" }, { "at": "…", "what": "edited in the web app", "by": "berta@…" } ],
  "result":  { "meta": {}, "segments": [], "turns": [], "voices": {} }
}
```
Voice samples are **time ranges** in the original recording (`voices[label].sample = [start, end]`);
no separate audio files are made. Voiceprints (`print`) only appear when the project's voice library is on.
In the web app every voice is anonymous by default (P01, P02…); a real name is a choice.

---

## Version 1 (Transkrip-era wording, kept for reference)
## wawancara.rangnge.json
```json
{
  "app": "Rangnge", "version": 1, "source": "wawancara.m4a",
  "request": { "engine": "laptop", "mode": "full", "by": "berta@…", "language": "id",
               "speakers": "auto", "created": "2026-11-27T18:00:00+00:00" },
  "status":  { "state": "queued", "progress": 0.42, "engine": "PARADISAEA",
               "updated": "…", "message": "" },
  "result":  { "meta": { "model": "large-v3-turbo", "engine": "this computer", "language": "id", "duration": 3605.2 },
               "segments": [ { "start": 1.2, "end": 5.8, "text": "…", "avg_logprob": -0.31,
                               "no_speech_prob": 0.01, "words": [[1.2, 1.5, " Selamat", 0.98]] } ],
               "turns": [[1.1, 5.9, 0]],
               "voices": { "Speaker 1": { "seconds": 812.4, "sample": [33.1, 47.9],
                                          "print": [/* 192 numbers, only if the voice library is on */],
                                          "suggestion": ["Ibu Rambu", 0.81, "strong"],
                                          "confirmed": "Ibu Rambu" } } }
}
```

- `request.mode`: `full` (transcribe and find speakers) or `speakers` (the words already exist,
  e.g. from the person's own OpenAI key; only find the voices).
- `request.speakers`: `auto`, a number `1`–`8`, or `none`.
- `status.state`: `queued` → `working` (progress 0–1, written about every 10 % or 45 s) → `done`
  or `failed` (with `message`). A `working` job not updated for 3 hours is picked up again.
- Voice suggestions: similarity ≥ 0.62 is "strong" (*sounds like*), 0.45–0.62 "maybe" (*might be*).
  Names are only filled in automatically when `settings.auto_assign_voices` is true.

## wawancara.transcript.md
While waiting, the web app writes a placeholder whose front matter has `status: queued`.
The engine replaces it with:
```
---
source: "wawancara.m4a"
transcribed: 2026-11-27 18:40
model: large-v3-turbo
engine: this computer
language: id
duration: 01:00:05
speakers: 3
status: draft
tags: [transcript]
---

# wawancara

[00:00:01] **Speaker 1:** Selamat pagi, Ibu…
```

## Version 1 laptop side (replaced on 28 Nov 2026 by version 2 above)
1. The project owner shares the folder with the engine's Google account (the web app offers a
   button), or keeps the folder in a shared drive the engine account belongs to.
2. On the laptop, in Google Drive: *Shared with me* → the folder → **Organise → Add shortcut to My Drive**.
3. Google Drive for desktop now shows it, e.g. `G:\My Drive\Rangnge - Berta`.
4. Rangnge desktop → **Engine** → *Add folder…*, then press **Check shared folders now** whenever
   you want to serve requests. Nothing runs in the background: Rangnge reads the folders only when
   the button is pressed, then works through the waiting requests one by one.
