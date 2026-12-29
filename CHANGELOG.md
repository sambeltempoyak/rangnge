# Changes

## 2.1 · 29 Dec 2026 · Ejak's Claude
**Both apps**
- Export to Word; subtitles that follow the real word times.
- Anonymous copies also replace names *inside* the text, never give two people one code, keep names out of
  the file name, and list other words that look like names for a last check.
- Find and replace, "next unsure passage", suggestions from your own corrections for the glossary, and playback
  that starts a breath earlier after a pause.
- "Find speakers again" keeps every corrected word. Names of two voices can be swapped.
- A voice is never given a real name by a suggestion; you choose it.

**Web app**
- Every transcript saves to its own file. Words typed just before opening another recording are no longer lost
  or saved into the wrong transcript.
- When the Google sign-in runs out (after an hour) or the internet drops, the words stay and are saved after one tap
  or as soon as the connection is back.
- A transcript that changed elsewhere is never written over: both versions are kept.
- Interrupted uploads carry on where they stopped. Orders can be cancelled. The engine's access ends when the
  transcript is back. Names of people are not sent to OpenAI.
- Split and join lines, undo, keyboard shortcuts, recordings from elsewhere in Drive, a privacy page.

**Engine**
- New people wait for the owner's yes; orders that name somebody else's files are caught.
- The person is told when, and why, a recording could not be transcribed. One bad order no longer stops the others.
- A download that broke off is finished and checked instead of being transcribed half. After a crash no order stays stuck.
- Transcribed text left in checkpoints is deleted with the rest of the cache.

**Windows app**
- Hear a few lines again in another language or with a more careful model.
- Picks up what the web app changed; keeps a copy when both changed the same transcript; says so when a file
  cannot be saved.
- An order that finishes while another is still downloading or being sent no longer gets stuck.
- The Small and Medium models work (they were downloaded without their word list, so they could not start).
- Letters are drawn at their normal weight (the font file used to show its thinnest cut).

## 2.0 · 28 Nov 2026
First Rangnge: Windows app with speakers, engine by order files, web app on Google Drive. Successor of Transkrip 1.2.
