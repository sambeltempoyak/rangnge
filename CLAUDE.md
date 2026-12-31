# Rangnge: rules for any Claude working here

Read `README.md`, `docs/ENGINE-PROTOCOL.md` and the top of `CHANGELOG.md` first.

## Decisions that stand (Ejak)
- **Nothing runs in the background.** The engine uses the network only at *Sync orders*, *Accept* and *Send back*; the web app
  looks for finished work when the page is opened again or on *Check now*.
- **Voices are anonymous by default.** A machine may suggest a name, never fill it in (unless a project switched that on).
- **No recordings, transcripts, voiceprints, keys or names of participants in this repository.** It is public.
- The engine account is `rezaarlianda@sokola.org`. No server, no paid services of our own.
- One star-orange element per screen, no red, phone first, English and Indonesian together (`docs/DESIGN.md`).

## Rules of the code
- The web app creates every shared file; the engine only rewrites existing files, and sets `rangnge_state` last.
- `web/js/transcript.js` and `desktop/app/transcript.py` are twins, as are `docx.js` and `exports.py`. Change both, run
  `node tests/web/cases.mjs --write`, read the difference in `tests/shared/expected.json`, then run both test suites.
- An order file is untrusted input. Keep the checks in `orders._read_order`.
- Files that may be in Drive are rewritten in place (`write_in_place`); files only on the laptop with `write_safe`.
- A new file in `web/js` goes into the `SHELL` list in `web/sw.js`; a new text goes into both languages in `i18n.js`.
- Version: `VERSION` in `web/js/app.js`, `web/sw.js`, `APP_VERSION` in `desktop/app/core.py`, `desktop/installer/VERSION.txt`.

## Publishing
Merging to `main` publishes: `web/` to GitHub Pages, `desktop/` as a Windows release. So work on a branch, open a pull
request, wait for *Tests* and *Windows app*, and let Ejak merge.
