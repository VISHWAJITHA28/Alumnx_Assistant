import { useState } from "react";
import { count, RATINGS, shortDay } from "@/lib/format";
import type { RatingCounts, RatingValue } from "@/lib/types";

const total = (c: RatingCounts) => c.happy + c.neutral + c.not_happy;

/** One bar per feedback source. The sources are never merged into a single figure. Select a part to see its chats. */
export function SentimentBars<S extends string>({ rows, chosen, onSelect }: {
  rows: { name: S; note: string; counts: RatingCounts }[];
  chosen: { source: S; rating: RatingValue } | null;
  onSelect: (source: S, rating: RatingValue) => void;
}) {
  return (
    <div className="space-y-6">
      {rows.map((row) => {
        const sum = total(row.counts);
        return (
          <div key={row.name}>
            <div className="flex items-baseline justify-between gap-3">
              <h3 className="font-semibold">{row.name}</h3>
              <span className="text-sm text-muted tabular-nums">{count(sum)} {sum === 1 ? "chat" : "chats"}</span>
            </div>
            <p className="mb-2 text-sm text-muted">{row.note}</p>
            {sum ? (
              <>
                <div className="flex h-7 gap-0.5" aria-hidden>
                  {RATINGS.filter((r) => row.counts[r.value]).map((r) => (
                    <div key={r.value} onClick={() => onSelect(row.name, r.value)} title={`${r.label}: ${row.counts[r.value]}`} className={`cursor-pointer rounded transition-[flex-grow,opacity] duration-500 hover:brightness-110 motion-reduce:transition-none ${r.bar} ${chosen && !(chosen.source === row.name && chosen.rating === r.value) ? "opacity-35" : ""}`} style={{ flexGrow: row.counts[r.value], flexBasis: 0 }} />
                  ))}
                </div>
                <div className="mt-2 flex flex-wrap gap-1.5">
                  {RATINGS.map((r) => {
                    const on = chosen?.source === row.name && chosen.rating === r.value;
                    return (
                      <button key={r.value} type="button" disabled={!row.counts[r.value]} aria-pressed={on} onClick={() => onSelect(row.name, r.value)} className={`flex cursor-pointer items-center gap-1.5 rounded-full border px-2.5 py-1 text-sm tabular-nums disabled:cursor-default disabled:opacity-50 ${on ? "border-ink bg-ink text-white" : "border-line enabled:hover:border-muted"}`}>
                        <span className={`size-2.5 rounded-xs ${r.bar}`} aria-hidden />{r.label} {row.counts[r.value]} ({Math.round((row.counts[r.value] / sum) * 100)}%)
                      </button>
                    );
                  })}
                </div>
              </>
            ) : <p className="text-sm">None in this period.</p>}
          </div>
        );
      })}
    </div>
  );
}

export function RankedBars({ rows, format = count, chosen, onSelect }: {
  rows: { name: string; value: number }[];
  format?: (n: number) => string;
  chosen?: string | null;
  onSelect?: (name: string) => void;
}) {
  const max = Math.max(...rows.map((r) => r.value), 0) || 1;
  return (
    <ul className="space-y-1">
      {rows.map((r) => {
        const body = (
          <>
            <span className="flex justify-between gap-3 text-sm"><span>{r.name}</span><span className="font-semibold tabular-nums">{format(r.value)}</span></span>
            <span className="mt-1 block h-2.5"><span className={`block h-full min-w-0.5 rounded-r bg-pine transition-[width,opacity] duration-500 motion-reduce:transition-none ${chosen && chosen !== r.name ? "opacity-35" : ""}`} style={{ width: `${(r.value / max) * 100}%` }} /></span>
          </>
        );
        return (
          <li key={r.name}>
            {onSelect ? (
              <button type="button" aria-pressed={chosen === r.name} onClick={() => onSelect(r.name)} className={`-mx-2 block w-[calc(100%+1rem)] cursor-pointer rounded-lg px-2 py-1.5 text-left ${chosen === r.name ? "bg-wall" : "hover:bg-panel"}`}>{body}</button>
            ) : <div className="py-1.5">{body}</div>}
          </li>
        );
      })}
    </ul>
  );
}

function niceMax(value: number): number {
  if (value <= 0) return 1;
  const unit = 10 ** Math.floor(Math.log10(value));
  return ([1, 2, 5, 10].find((m) => m * unit >= value) ?? 10) * unit;
}

/** Daily columns on the dark panel. Hover or focus a day to read it, select it to see that day's chats. */
export function DailyColumns({ label, data, format, max: fixed, chosen, onSelect }: {
  label: string;
  data: { day: string; value: number | null }[];
  format: (n: number) => string;
  max?: number;
  chosen: string | null;
  onSelect: (day: string) => void;
}) {
  const [at, setAt] = useState<number | null>(null);
  const max = fixed ?? niceMax(Math.max(...data.map((d) => d.value ?? 0), 0));
  const shown = at === null ? null : data[at];
  const read = (d: { value: number | null }) => (d.value === null ? "No questions" : format(d.value));
  const ticks = data.length < 3 ? data.map((_, i) => i) : [0, Math.floor((data.length - 1) / 2), data.length - 1];
  return (
    <div className="flex gap-3">
      <div className="flex h-48 w-12 shrink-0 flex-col justify-between text-right text-xs text-white/75 tabular-nums" aria-hidden>
        <span className="-mt-2">{format(max)}</span><span>{format(max / 2)}</span><span className="-mb-2">{format(0)}</span>
      </div>
      <div className="min-w-0 flex-1">
        <div role="group" aria-label={`${label} by day`} className="relative flex h-48 items-stretch border-b border-white/40" onPointerLeave={() => setAt(null)}>
          <div className="pointer-events-none absolute inset-x-0 top-0 border-t border-white/15" />
          <div className="pointer-events-none absolute inset-x-0 top-1/2 border-t border-white/15" />
          {data.map((d, i) => (
            <button key={d.day} type="button" aria-pressed={chosen === d.day} aria-label={`${shortDay(d.day)}: ${read(d)}`} onPointerEnter={() => setAt(i)} onFocus={() => setAt(i)} onBlur={() => setAt(null)} onClick={() => onSelect(d.day)} className={`relative flex min-w-0 flex-1 cursor-pointer items-end justify-center rounded-t px-px ${at === i || chosen === d.day ? "bg-white/10" : ""}`}>
              {!!d.value && <span className={`block w-full max-w-14 rounded-t bg-sun transition-[height,opacity] duration-500 motion-reduce:transition-none ${chosen && chosen !== d.day ? "opacity-35" : ""}`} style={{ height: `max(2px, ${(d.value / max) * 100}%)` }} />}
            </button>
          ))}
          {shown && at !== null && (
            <div className="pointer-events-none absolute -top-3 z-10 rounded-lg bg-white px-3 py-1.5 text-sm whitespace-nowrap text-ink shadow-lg" style={{ left: `${((at + 0.5) / data.length) * 100}%`, transform: `translateX(-${((at + 0.5) / data.length) * 100}%)` }}>
              <strong className="tabular-nums">{read(shown)}</strong> <span className="text-muted">{shortDay(shown.day)}</span>
            </div>
          )}
        </div>
        <div className="relative mt-1.5 h-4 text-xs text-white/75">
          {ticks.map((i) => <span key={i} className="absolute whitespace-nowrap" style={{ left: `${((i + 0.5) / data.length) * 100}%`, transform: `translateX(-${data.length < 3 ? 50 : (i / (data.length - 1)) * 100}%)` }}>{shortDay(data[i].day)}</span>)}
        </div>
      </div>
    </div>
  );
}
