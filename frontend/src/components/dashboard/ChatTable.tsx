import { useState } from "react";
import { count, day, RATINGS, usd } from "@/lib/format";
import type { ConversationRow } from "@/lib/types";

const PAGE = 12;
type Column = { label: string; value: (c: ConversationRow) => string | number; right?: boolean };
/** From -1 (all not happy) to 1 (all happy). Chats without a rating sort last. */
const mood = ({ ratings: r }: ConversationRow) => {
  const all = r.happy + r.neutral + r.not_happy;
  return all ? (r.happy - r.not_happy) / all : -2;
};
const COLUMNS: Column[] = [
  { label: "First message", value: (c) => c.title.toLowerCase() },
  { label: "Sentiment", value: (c) => mood(c) },
  { label: "Source", value: (c) => c.source ?? "" },
  { label: "Questions", value: (c) => c.questions, right: true },
  { label: "Tokens in / out", value: (c) => c.input + c.output, right: true },
  { label: "Cost", value: (c) => c.cost, right: true },
  { label: "Last active", value: (c) => c.updated_at, right: true },
];

export function ChatTable({ rows, onOpen }: { rows: ConversationRow[]; onOpen: (id: string) => void }) {
  const [sort, setSort] = useState({ column: 6, down: true });
  const [visible, setVisible] = useState(PAGE);
  const { value } = COLUMNS[sort.column];
  const sorted = [...rows].sort((a, b) => {
    const [x, y] = [value(a), value(b)];
    return (x < y ? -1 : x > y ? 1 : 0) * (sort.down ? -1 : 1);
  });
  if (!rows.length) return <p className="py-6 text-center text-muted">No chats match. Clear a filter or change the search.</p>;
  return (
    <>
      <div className="overflow-x-auto">
        <table className="w-full min-w-[760px] text-left text-sm">
          <thead className="text-muted">
            <tr>
              {COLUMNS.map((c, i) => (
                <th key={c.label} aria-sort={sort.column !== i ? undefined : sort.down ? "descending" : "ascending"} className={`pb-1 font-medium ${c.right ? "pl-3 text-right" : "pr-3"}`}>
                  <button type="button" onClick={() => setSort({ column: i, down: sort.column === i ? !sort.down : i > 0 })} className={`cursor-pointer rounded py-1 whitespace-nowrap hover:text-ink ${sort.column === i ? "font-semibold text-ink" : ""}`}>
                    {c.right && sort.column === i && <span aria-hidden>{sort.down ? "↓" : "↑"} </span>}{c.label}{!c.right && sort.column === i && <span aria-hidden> {sort.down ? "↓" : "↑"}</span>}
                  </button>
                </th>
              ))}
            </tr>
          </thead>
          <tbody className="tabular-nums">
            {sorted.slice(0, visible).map((c) => {
              const given = RATINGS.filter((r) => c.ratings[r.value]);
              return (
                <tr key={c.id} onClick={() => onOpen(c.id)} className="cursor-pointer border-t border-line hover:bg-wall/60">
                  <td className="max-w-72 py-3 pr-3"><button type="button" onClick={(e) => { e.stopPropagation(); onOpen(c.id); }} className="block w-full cursor-pointer truncate text-left font-medium text-pine">{c.title}</button></td>
                  <td className="pr-3 whitespace-nowrap" title={c.reason}>{given.length ? given.map((r) => <span key={r.value} className="block"><span aria-hidden>{r.face}</span> {r.label}{c.ratings[r.value] > 1 && ` × ${c.ratings[r.value]}`}</span>) : <span className="text-muted">Not yet</span>}</td>
                  <td className="pr-3 whitespace-nowrap">{c.source && <span className={`rounded px-2 py-0.5 ${c.source === "Human Provided" ? "bg-ink text-white" : "border border-dashed border-muted"}`}>{c.source}</span>}</td>
                  <td className="pl-3 text-right">{c.questions}</td>
                  <td className="pl-3 text-right whitespace-nowrap">{count(c.input)} / {count(c.output)}</td>
                  <td className="pl-3 text-right">{usd(c.cost)}</td>
                  <td className="pl-3 text-right whitespace-nowrap">{day(c.updated_at)}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      {rows.length > visible && <button type="button" onClick={() => setVisible(visible + PAGE)} className="mt-3 cursor-pointer rounded-full border border-line px-4 py-2 text-sm font-medium hover:bg-panel">Show more ({count(rows.length - visible)} left)</button>}
    </>
  );
}
