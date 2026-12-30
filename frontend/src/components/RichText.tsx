import { Fragment } from "react";

const TOKEN = /(\*\*[^*]+\*\*|https?:\/\/[^\s)]+|[\w.+-]+@[\w-]+\.[\w.]*\w|\b(?:alumnx\.com|linkedin\.com)(?:\/[\w/-]*)?)/g;

function inline(text: string) {
  return text.split(TOKEN).map((part, i) => {
    if (i % 2 === 0) return <Fragment key={i}>{part}</Fragment>;
    if (part.startsWith("**")) return <strong key={i} className="font-semibold">{part.slice(2, -2)}</strong>;
    const href = part.includes("@") ? `mailto:${part}` : part.startsWith("http") ? part : `https://${part}`;
    return (
      <a key={i} href={href} target="_blank" rel="noopener noreferrer" className="break-words text-pine underline underline-offset-2">
        {part}
      </a>
    );
  });
}

/** Renders the few formats replies use: paragraphs, bullets, bold and links. Never raw HTML. */
export function RichText({ text }: { text: string }) {
  const blocks: { list: boolean; lines: string[] }[] = [];
  for (const line of text.split("\n")) {
    const bullet = /^\s*[-*•]\s+/.exec(line);
    const last = blocks.at(-1);
    if (!line.trim()) blocks.push({ list: false, lines: [] });
    else if (last && last.list === !!bullet && last.lines.length) last.lines.push(bullet ? line.slice(bullet[0].length) : line);
    else blocks.push({ list: !!bullet, lines: [bullet ? line.slice(bullet[0].length) : line] });
  }
  return (
    <div className="space-y-2 break-words">
      {blocks.filter((b) => b.lines.length).map((block, i) =>
        block.list ? (
          <ul key={i} className="list-disc space-y-1 pl-5">{block.lines.map((l, j) => <li key={j}>{inline(l)}</li>)}</ul>
        ) : (
          <p key={i} className="whitespace-pre-line">{inline(block.lines.join("\n"))}</p>
        ),
      )}
    </div>
  );
}
