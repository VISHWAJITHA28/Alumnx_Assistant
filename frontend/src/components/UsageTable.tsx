import { count, usd } from "@/lib/format";
import type { Usage } from "@/lib/types";

/** Tokens and cost per stage, for one reply or a whole chat. */
export function UsageTable({ usage, caption }: { usage: Usage; caption: string }) {
  if (!usage.stages.length) return <p className="text-sm text-muted">No AI model was used, so this cost nothing.</p>;
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-left text-[13px] tabular-nums">
        <caption className="pb-1 text-left text-muted">{caption}</caption>
        <thead className="text-muted">
          <tr>
            <th className="py-1 pr-3 font-medium">Stage</th>
            <th className="py-1 pr-3 text-right font-medium">Tokens in</th>
            <th className="py-1 pr-3 text-right font-medium">Tokens out</th>
            <th className="py-1 text-right font-medium">Cost</th>
          </tr>
        </thead>
        <tbody>
          {usage.stages.map((s) => (
            <tr key={s.stage} className="border-t border-line">
              <td className="py-1 pr-3">{s.stage}{s.calls > 1 && <span className="text-muted"> ×{s.calls}</span>}</td>
              <td className="py-1 pr-3 text-right">{count(s.input)}</td>
              <td className="py-1 pr-3 text-right">{count(s.output)}</td>
              <td className="py-1 text-right">{usd(s.cost)}</td>
            </tr>
          ))}
          <tr className="border-t border-ink/40 font-semibold">
            <td className="py-1 pr-3">Total</td>
            <td className="py-1 pr-3 text-right">{count(usage.input)}</td>
            <td className="py-1 pr-3 text-right">{count(usage.output)}</td>
            <td className="py-1 text-right">{usd(usage.cost)}</td>
          </tr>
        </tbody>
      </table>
    </div>
  );
}
