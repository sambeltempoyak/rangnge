// Everything the web app works out from the shared conversation. `node tests/web/cases.mjs --write` after a
// deliberate change; then read the difference, and run the desktop tests, which must agree with it.
import fs from "node:fs";
import * as T from "../../web/js/transcript.js";
const dir = new URL("../shared/", import.meta.url);
export const input = JSON.parse(fs.readFileSync(new URL("input.json", dir), "utf8"));
export function results(x = input) {
  const doc = () => T.parse(x.md), after = (f) => { const d = doc(), r = f(d); return { r, lines: d.lines.map((l) => [l.t, l.spk, l.text]) }; };
  const p = T.toPseudonymous(doc(), x.profiles, x.hide);
  return {
    roundTrip: T.serialize(doc()), glossary: after((d) => T.applyGlossary(d, x.glossary)), glossaryTwice: after((d) => { T.applyGlossary(d, x.glossary); return T.applyGlossary(d, x.glossary); }),
    rename: after((d) => T.renameSpeakers(d, x.rename)), doubt: [...T.doubtLines(doc().lines, x.segments)],
    learned: T.learned(doc(), x.segments, []), text: T.toText(doc()), srt: T.toSrt(doc(), x.duration, x.segments),
    replace: x.replace.map((o) => after((d) => T.replaceAll(d, o.find, o.rep, o))),
    split: x.split.map((o) => after((d) => T.splitLine(d, o.line, o.at, x.segments, o.now))), merge: x.merge.map((i) => after((d) => T.mergeUp(d, i))),
    anonymous: { text: p.text, codes: p.codes, title: p.title, key: p.key, check: p.check }, stem: [T.safeStem("uji Rambu", p.codes), T.safeStem("rekaman 3", p.codes)],
  };
}
if (process.argv.includes("--write")) fs.writeFileSync(new URL("expected.json", dir), JSON.stringify(results(), null, 1) + "\n");
