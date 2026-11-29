import { Fragment, ReactNode } from "react";

/** Small markdown subset for chat answers: paragraphs, bold, italic, inline and fenced code, bullet and numbered lists, headings, [n] source markers. Builds React nodes, never HTML strings. */
function inline(text: string, onCite?: (n: number) => void, keyBase = ""): ReactNode[] {
  const out: ReactNode[] = [];
  const re = /(`[^`\n]+`)|(\*\*[^*\n]+\*\*)|(\*[^*\n]+\*)|(\[(\d{1,2})\])/g;
  let last = 0, m: RegExpExecArray | null, i = 0;
  while ((m = re.exec(text))) {
    if (m.index > last) out.push(text.slice(last, m.index));
    const k = `${keyBase}-${i++}`;
    if (m[1]) out.push(<code key={k} dir="ltr" className="rounded bg-raise px-1.5 py-0.5 font-mono text-[0.85em]">{m[1].slice(1, -1)}</code>);
    else if (m[2]) out.push(<strong key={k} className="font-semibold">{m[2].slice(2, -2)}</strong>);
    else if (m[3]) out.push(<em key={k}>{m[3].slice(1, -1)}</em>);
    else if (onCite) out.push(<sup key={k} className="mx-0.5 text-[0.7em] text-accent">[{m[5]}]</sup>);
    else out.push(m[0]);
    last = m.index + m[0].length;
  }
  if (last < text.length) out.push(text.slice(last));
  return out;
}

export function Markdown({ text, onCite }: { text: string; onCite?: (n: number) => void }) {
  const lines = text.replace(/\r\n/g, "\n").split("\n");
  const blocks: ReactNode[] = [];
  let i = 0, key = 0;
  while (i < lines.length) {
    const line = lines[i];
    if (!line.trim()) { i++; continue; }
    const fence = line.match(/^```(\w*)/);
    if (fence) {
      const body: string[] = []; i++;
      while (i < lines.length && !lines[i].startsWith("```")) body.push(lines[i++]);
      i++;
      blocks.push(<pre key={key++} dir="ltr" className="overflow-x-auto rounded-lg border border-line bg-raise p-3 font-mono text-xs leading-relaxed"><code>{body.join("\n")}</code></pre>);
      continue;
    }
    const h = line.match(/^(#{1,4})\s+(.*)/);
    if (h) { blocks.push(<p key={key++} dir="auto" className="font-semibold">{inline(h[2], onCite, `h${key}`)}</p>); i++; continue; }
    const ul = /^\s*[-*•]\s+/, ol = /^\s*\d+[.)]\s+/;
    if (ul.test(line) || ol.test(line)) {
      const ordered = ol.test(line), re = ordered ? ol : ul, items: string[] = [];
      while (i < lines.length && re.test(lines[i])) {
        let item = lines[i].replace(re, ""); i++;
        while (i < lines.length && lines[i].trim() && /^\s{2,}\S/.test(lines[i]) && !ul.test(lines[i]) && !ol.test(lines[i])) item += " " + lines[i++].trim();
        items.push(item);
      }
      const L = ordered ? "ol" : "ul", n = key++;
      blocks.push(
        <L key={n} dir="auto" className={ordered ? "list-decimal space-y-1.5 ps-6" : "list-disc space-y-1.5 ps-6"}>
          {items.map((t, j) => <li key={j} dir="auto">{inline(t, onCite, `l${n}-${j}`)}</li>)}
        </L>,
      );
      continue;
    }
    const para: string[] = [];
    while (i < lines.length && lines[i].trim() && !/^```/.test(lines[i]) && !/^#{1,4}\s/.test(lines[i]) && !ul.test(lines[i]) && !ol.test(lines[i])) para.push(lines[i++]);
    const n = key++;
    blocks.push(<p key={n} dir="auto">{para.map((t, j) => <Fragment key={j}>{j > 0 && <br />}{inline(t, onCite, `p${n}-${j}`)}</Fragment>)}</p>);
  }
  return <div className="space-y-3 leading-relaxed">{blocks}</div>;
}
