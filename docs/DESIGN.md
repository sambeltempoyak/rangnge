---
id: rangnge
app: Rangnge
style: B. Sokola, in Pawon's grammar
for: Ejak, Berta and other researchers (Sokola and beyond)
live: GitHub Pages (web), Releases (Windows)
repo: sambeltempoyak/rangnge (public)
version: 2.1
updated: 2026-12-29
---
# Rangnge — design brief

## 1. In one breath
Rangnge (Laboya, West Sumba: *to hear*) turns field recordings into transcripts with the voices
kept apart. The picture is a forest clearing at dawn: off-white paper, Sokola green coming up from
the ground, the sun rising top-right and — at night — one star. It should feel like a careful
field assistant who listens well and never takes the credit or the data.

## 2. Mood → feature
| Quality | Feature |
|---|---|
| A clearing at dawn | Day page: sun glow top-right, green haze bottom-left, paper grain |
| One star at night | Night page: dark earth, green forest glow, star-orange light far off |
| Listening | The logo motif: a voice and three arcs that softly pulse while an engine works |
| Paper and cloth | Translucent glass cards with a white sheen on the top edge; batik brown and green as speaker colours |
| Respect for the person speaking | "Who is speaking?" always asks; suggestions are worded "sounds like / might be" |

## 3. Palette (Sokola, style B)
Sokola green `#465A0C` (primary) · deep green `#2F3D08` · stem green `#B3D56E` (night accent) ·
logo black `#342C2A` (ink) · star orange `#DB8806` and sun `#DFB044` (**the one warm element per
screen**, and "worth a second listen") · off-white `#E8E5D4` / paper `#FCFBF6` · batik green `#475B28` ·
batik brown `#785E44`. No red anywhere: a failed job is batik brown, a doubtful line is a star-orange
wave. Speaker colours rotate: green, star, brown, batik green, indigo, stem, sun, then soft companions.

Gradients: green `150deg #2F3D08 → #465A0C 55% → #6B8A1E`; star `150deg #F0C25A → #DFB044 40% → #DB8806`;
card (day) `165deg rgba(252,251,246,.82) → rgba(236,233,219,.66)`, blur 14 px.

## 4. Type
Averia Libre (titles, the Sokola/Lumbung display face) · Nunito Sans (text). Eyebrows 11 px, 700,
tracking .14em, uppercase. Self-hosted (OFL).

## 5. Shape, depth, motion
Radii 18 / 12 / 8. Hairline borders, sheen inset, soft long shadows. Bottom sheets on phones,
centred dialogs on wide screens. Rise-in `.enter`, easing `cubic-bezier(.2,.7,.2,1)`; arcs pulse
slowly. `prefers-reduced-motion` switches all motion off.

## 6. Voice
Warm, short, Indonesian-friendly, never shaming. "Waiting for laptop Ejak." "The engine could not
finish this one." "The machine was unsure here — worth a second listen."

## 7. Layout
Phone first: list → recording, with Back. ≥ 900 px: list pane (360 px, sticky) beside the recording.
Desktop app: Obsidian-style three panes, gradient top bar, star-orange primary action.

## 8. Features
Upload to own Drive · player with doubt marks on the timeline, speed, follow · editable lines with
coloured speaker chips · next unsure passage · find and replace, undo, split and join · corrections it learns
from you, offered for the glossary · "Who is speaking?" with listen buttons and library suggestions · send to a
laptop engine (with a share helper) · own-key OpenAI transcription in the browser · glossary ·
speaker profiles (name, role, code, colour) · opt-in voice library · export: Word, .md, clean .txt,
anonymous Word or .txt (names inside the text too) + separate key, .srt · copy line as quote with reference · English / Indonesia · day / night.

## 9. Signature elements
`rangnge-arcs` (logo motif) · `rangnge-dawn` (page) · `rangnge-star-action` · `rangnge-speaker-chips` ·
`rangnge-doubt-wave` · `rangnge-files-protocol` (web app ↔ laptop by Drive files only).

## 10. Plumbing worth reusing
No server: Google Drive (`drive.file`) is the database; the web app creates every shared file first,
engines rewrite contents in place. Bring-your-own-key: keys stay on the user's device.

## 11. Rules that must hold
One star element per screen · no red · voices are suggested, never silently assigned unless the
project allows it · voiceprints opt-in, per project, deletable · no recordings in the repo · no keys in config.

## 12. Credits
Name from *Kamus Budaya Hodana: Laboya – Indonesia* (2025), compiled by Sokola colleagues with the
Hodana community. Speaker models: pyannote segmentation 3.0 (MIT), 3D-Speaker CAM++ (Apache 2.0),
via sherpa-onnx. Speech: Whisper (MIT) via faster-whisper.

## 13. Where the code lives
`web/css/app.css` (tokens) · `web/js/ui.js` (`arcs()`) · `desktop/app/gui.py` (`LIGHT`/`DARK`, `qss()`) ·
`desktop/assets/rangnge.ico`.
