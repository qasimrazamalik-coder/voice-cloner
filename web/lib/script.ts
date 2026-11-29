export type ParseResult = { rows: { voice: string; text: string }[]; failed: { line: number; text: string; reason: ParseFail }[] };
/** Why a pasted line was skipped; the page turns it into words in the interface language. */
export type ParseFail = { kind: "noSpeaker" } | { kind: "notVoice"; name: string } | { kind: "nothingAfter" };

/** `Ali: Assalam o alaikum` → speaker "Ali". The name before the first colon must match a voice (any letter case). Blank lines are skipped. */
export function parseScript(src: string, voices: string[]): ParseResult {
  const byLower = new Map(voices.map(v => [v.toLowerCase(), v]));
  const rows: ParseResult["rows"] = [], failed: ParseResult["failed"] = [];
  src.split(/\r?\n/).forEach((raw, i) => {
    const line = raw.trim();
    if (!line) return;
    const at = line.search(/[:：]/);
    if (at <= 0) { failed.push({ line: i + 1, text: line, reason: { kind: "noSpeaker" } }); return; }
    const name = line.slice(0, at).trim(), text = line.slice(at + 1).trim();
    const voice = byLower.get(name.toLowerCase());
    if (!voice) { failed.push({ line: i + 1, text: line, reason: { kind: "notVoice", name } }); return; }
    if (!text) { failed.push({ line: i + 1, text: line, reason: { kind: "nothingAfter" } }); return; }
    rows.push({ voice, text });
  });
  return { rows, failed };
}
