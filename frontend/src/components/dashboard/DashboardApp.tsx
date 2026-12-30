"use client";

import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import { adminApi, adminLogin, ApiError, isAdmin } from "@/lib/api";
import { compact, count, RATINGS, shortDay, time, usd } from "@/lib/format";
import type { ConversationDetail, Dashboard, RatingCounts, RatingValue, Source } from "@/lib/types";
import { MessageBubble } from "../chat/MessageBubble";
import { Logo } from "../Logo";
import { UsageTable } from "../UsageTable";
import { ChatTable } from "./ChatTable";
import { DailyColumns, RankedBars, SentimentBars } from "./Charts";

const PERIODS = [[7, "7 days"], [30, "30 days"], [90, "90 days"]] as const;
const words = (e: unknown) => (e instanceof ApiError ? e.message : "Something went wrong. Please try again.");

export function DashboardApp() {
  const [signedIn, setSignedIn] = useState<boolean | null>(null);
  useEffect(() => {
    const check = async () => setSignedIn(isAdmin());
    void check();
  }, []);
  if (signedIn === null) return null;
  return signedIn ? <Board onSignedOut={() => setSignedIn(false)} /> : <SignIn onDone={() => setSignedIn(true)} />;
}

function SignIn({ onDone }: { onDone: () => void }) {
  const [password, setPassword] = useState("");
  const [problem, setProblem] = useState("");
  const [busy, setBusy] = useState(false);
  return (
    <main className="grid min-h-dvh place-items-center wallpaper p-4">
      <form
        className="w-full max-w-sm rounded-2xl bg-white p-6"
        onSubmit={async (e) => {
          e.preventDefault();
          setBusy(true);
          setProblem("");
          try { await adminLogin(password); onDone(); } catch (error) { setProblem(words(error)); setBusy(false); }
        }}
      >
        <h1 className="text-xl font-bold">Assistant analytics</h1>
        <p className="mt-1 text-muted">For the Alumnx team.</p>
        <label htmlFor="password" className="mt-5 block font-medium">Dashboard password</label>
        <input id="password" type="password" autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} className="mt-1 w-full rounded-lg border border-muted/60 px-3 py-2.5" />
        {problem && <p role="alert" className="mt-2 text-sm text-unhappy">{problem}</p>}
        <button disabled={busy} className="mt-4 w-full cursor-pointer rounded-lg bg-pine py-2.5 font-semibold text-white hover:bg-pine-dark disabled:opacity-60">Open dashboard</button>
      </form>
    </main>
  );
}

function Card({ title, note, action, children }: { title: string; note?: string; action?: React.ReactNode; children: React.ReactNode }) {
  return (
    <section className="min-w-0 rounded-2xl bg-white p-5">
      <div className="flex items-start justify-between gap-3">
        <div><h2 className="text-lg font-bold">{title}</h2>{note && <p className="text-sm text-muted">{note}</p>}</div>
        {action}
      </div>
      <div className="mt-4">{children}</div>
    </section>
  );
}

function Board({ onSignedOut }: { onSignedOut: () => void }) {
  const [days, setDays] = useState(30);
  const [data, setData] = useState<Dashboard | null>(null);
  const [problem, setProblem] = useState("");
  const [detail, setDetail] = useState<ConversationDetail | null>(null);
  const [updated, setUpdated] = useState("");
  const [loading, setLoading] = useState(false);
  const latest = useRef(0);

  /** `judge` also rates quiet chats, which uses the AI, so the automatic refresh leaves it out. */
  const load = useCallback(async (period: number, judge = true) => {
    const mine = ++latest.current;
    if (judge) setLoading(true);
    const fetchBoard = () => adminApi<Dashboard>(`/api/admin/dashboard?days=${period}`);
    try {
      const first = await fetchBoard();
      if (mine !== latest.current) return;
      setData(first);
      setProblem("");
      setUpdated(time(new Date().toISOString()));
      if (!judge) return;
      // Then judge any quiet, unrated chats and show the result.
      const { evaluated } = await adminApi<{ evaluated: number }>("/api/admin/evaluate", { method: "POST" });
      if (evaluated) {
        const second = await fetchBoard();
        if (mine === latest.current) setData(second);
      }
    } catch (e) {
      if (e instanceof ApiError && e.status === 401) onSignedOut();
      else if (mine === latest.current) setProblem(words(e));
    } finally {
      if (mine === latest.current) setLoading(false);
    }
  }, [onSignedOut]);

  useEffect(() => {
    const run = async () => { await load(days); };
    void run();
    const timer = setInterval(() => { if (!document.hidden) void load(days, false); }, 60_000);
    return () => clearInterval(timer);
  }, [days, load]);

  async function openChat(id: string) {
    try { setDetail(await adminApi<ConversationDetail>(`/api/admin/conversations/${id}`)); } catch (e) { setProblem(words(e)); }
  }

  return (
    <div className="min-h-dvh bg-wall">
      <header className="on-dark bg-pine text-white">
        <div className="mx-auto flex max-w-7xl flex-wrap items-center gap-x-4 gap-y-2 px-4 py-3 sm:px-6">
          <Logo />
          <h1 className="text-lg font-bold">Assistant analytics</h1>
          <Link href="/" className="text-sm underline underline-offset-4">Open the chat</Link>
          <button type="button" disabled={loading} onClick={() => load(days)} className="ml-auto cursor-pointer rounded-full px-3 py-1.5 text-sm hover:bg-white/10 disabled:cursor-default">{loading ? "Updating…" : <>Refresh{updated && <span className="text-white/75"> (updated {updated})</span>}</>}</button>
          <div role="group" aria-label="Period" className="flex rounded-full bg-pine-dark p-1 text-sm">
            {PERIODS.map(([value, label]) => (
              <button key={value} type="button" aria-pressed={days === value} onClick={() => setDays(value)} className={`cursor-pointer rounded-full px-3 py-1.5 ${days === value ? "bg-white font-semibold text-ink" : ""}`}>{label}</button>
            ))}
          </div>
        </div>
      </header>
      <main className="mx-auto max-w-7xl space-y-4 px-4 py-5 sm:px-6">
        {problem && <p role="alert" className="rounded-lg bg-white p-4">{problem} <button type="button" onClick={() => load(days)} className="cursor-pointer font-medium text-pine underline">Try again</button></p>}
        {!data ? !problem && <p className="p-4 text-muted">Loading…</p> : !data.totals.conversations ? (
          <p className="rounded-lg bg-white p-6">No chats in this period. <Link href="/" className="text-pine underline">Open the chat</Link> and ask something to see it here.</p>
        ) : <Results key={days} data={data} onOpen={openChat} />}
      </main>
      {detail && <Detail chat={detail} onClose={() => setDetail(null)} />}
    </div>
  );
}

type Filters = { day: string | null; type: string | null; gap: string | null; feeling: { source: Source; rating: RatingValue } | null };
const NONE: Filters = { day: null, type: null, gap: null, feeling: null };
const rate = (part: number, whole: number) => (whole ? (part / whole) * 100 : null);
const plural = (n: number, thing: string) => `${count(n)} ${thing}${n === 1 ? "" : "s"}`;
const sum = (r: RatingCounts) => r.happy + r.neutral + r.not_happy;
const percent = (n: number) => `${Math.round(n)}%`;

function Results({ data, onOpen }: { data: Dashboard; onOpen: (id: string) => void }) {
  const t = data.totals;
  const { "Human Provided": human, "AI Evaluated": ai } = data.feedback.by_source;
  const [metric, setMetric] = useState(0);
  const [filters, setFilters] = useState(NONE);
  const [search, setSearch] = useState("");
  const [stageUnit, setStageUnit] = useState<"cost" | "tokens">("cost");
  const chats = useRef<HTMLElement>(null);

  /** Selecting the same thing again turns the filter off. */
  const toggle = <K extends keyof Filters>(key: K, value: Filters[K]) =>
    setFilters((f) => ({ ...f, [key]: JSON.stringify(f[key]) === JSON.stringify(value) ? null : value }));

  const answered = rate(t.answered, t.asked);
  const metrics = [
    { label: "Questions", value: count(t.questions), note: `in ${count(t.conversations)} ${t.conversations === 1 ? "chat" : "chats"}`, format: count, of: (d: Dashboard["daily"][number]) => d.questions as number | null },
    { label: "Answered from the Knowledge Base", value: answered === null ? "–" : percent(answered), note: `${count(t.answered)} of ${count(t.asked)} Alumnx questions`, format: percent, max: 100, of: (d: Dashboard["daily"][number]) => rate(d.answered, d.asked) },
    { label: "Tokens", value: compact(t.tokens), note: `${compact(t.input)} in, ${compact(t.output)} out`, format: compact, of: (d: Dashboard["daily"][number]) => d.tokens as number | null },
    { label: "Estimated cost", value: usd(t.cost), note: `${usd(t.questions ? t.cost / t.questions : 0)} per question`, format: usd, of: (d: Dashboard["daily"][number]) => d.cost as number | null },
  ];
  const current = metrics[metric];

  const wanted = search.trim().toLowerCase();
  const rows = data.conversations.filter((c) =>
    (!filters.day || c.days.includes(filters.day)) && (!filters.type || c.types.includes(filters.type))
    && (!filters.gap || c.gaps.some((g) => g.toLowerCase().trim() === filters.gap))
    && (!filters.feeling || (c.source === filters.feeling.source && c.ratings[filters.feeling.rating] > 0))
    && (!wanted || c.title.toLowerCase().includes(wanted)));
  const chips = [
    filters.day && { key: "day" as const, text: shortDay(filters.day) },
    filters.type && { key: "type" as const, text: filters.type },
    filters.gap && { key: "gap" as const, text: `Not covered: ${filters.gap}` },
    filters.feeling && { key: "feeling" as const, text: `${RATINGS.find((r) => r.value === filters.feeling!.rating)!.label}, ${filters.feeling.source}` },
  ].filter((c) => !!c);

  return (
    <>
      <section aria-label="Overview" className="on-dark overflow-hidden rounded-2xl bg-pine-dark text-white">
        <div className="grid grid-cols-2 lg:grid-cols-4">
          {metrics.map((m, i) => (
            <button key={m.label} type="button" aria-pressed={metric === i} onClick={() => setMetric(i)} className={`flex cursor-pointer flex-col border-b-4 p-4 text-left -outline-offset-4 transition-colors sm:p-5 ${metric === i ? "border-sun bg-white/10" : "border-white/10 hover:bg-white/5"}`}>
              <span className="text-sm text-white/85">{m.label}</span>
              <span className="mt-auto pt-2 text-3xl font-bold sm:text-4xl">{m.value}</span>
              <span className="mt-1 text-sm text-white/75">{m.note}</span>
            </button>
          ))}
        </div>
        <div className="p-4 pt-6 sm:p-6">
          <h2 className="mb-5 font-semibold">{current.label} by day <span className="block text-sm font-normal text-white/75 sm:inline">Select a day to see its chats</span></h2>
          <DailyColumns label={current.label} data={data.daily.map((d) => ({ day: d.day, value: current.of(d) }))} format={current.format} max={current.max} chosen={filters.day} onSelect={(d) => toggle("day", d)} />
        </div>
      </section>
      <div className="grid gap-4 lg:grid-cols-2">
        <Card title="How people felt" note="Every rating counts, so one chat can have several. The AI only judges chats nobody rated.">
          <SentimentBars chosen={filters.feeling} onSelect={(source, rating) => toggle("feeling", { source, rating })} rows={[
            { name: "Human Provided", note: "Chosen by the user on a reply", total: `${plural(sum(human), "rating")} in ${plural(data.feedback.rated_chats, "chat")}`, counts: human },
            { name: "AI Evaluated", note: "Inferred from the chat because no rating was given", total: plural(sum(ai), "chat"), counts: ai },
          ]} />
          {data.feedback.not_judged > 0 && <p className="mt-4 text-sm text-muted">{count(data.feedback.not_judged)} not judged yet. Chats are judged once they go quiet.</p>}
        </Card>
        <Card title="What people ask about" note="Select a type to see its chats">
          <RankedBars rows={data.question_types.map((q) => ({ name: q.name, value: q.count }))} chosen={filters.type} onSelect={(name) => toggle("type", name)} />
        </Card>
        <Card title="Questions to add to the Knowledge Base" note="Asked, but not covered. Select one to see who asked.">
          {data.gaps.length ? (
            <ul className="-mx-2 max-h-96 divide-y divide-line overflow-y-auto">
              {data.gaps.map((g) => {
                const key = g.topic.toLowerCase().trim();
                return (
                  <li key={key}>
                    <button type="button" aria-pressed={filters.gap === key} onClick={() => toggle("gap", key)} className={`flex w-full cursor-pointer gap-3 px-2 py-2.5 text-left -outline-offset-2 ${filters.gap === key ? "bg-wall" : "hover:bg-panel"}`}>
                      <span className="grid h-7 min-w-12 shrink-0 place-items-center rounded-full bg-sun px-2 text-sm font-bold tabular-nums">{g.count}×</span>
                      <span className="min-w-0"><span className="block font-semibold first-letter:uppercase">{g.topic}</span><span className="block text-sm break-words text-muted">“{g.example}”</span></span>
                    </button>
                  </li>
                );
              })}
            </ul>
          ) : <p>Every question in this period was covered.</p>}
        </Card>
        <Card title="Where the money goes" note="By stage of the agent" action={
          <div role="group" aria-label="Measure" className="flex rounded-full bg-wall p-1 text-sm">
            {(["cost", "tokens"] as const).map((u) => <button key={u} type="button" aria-pressed={stageUnit === u} onClick={() => setStageUnit(u)} className={`cursor-pointer rounded-full px-3 py-1 first-letter:uppercase ${stageUnit === u ? "bg-white font-semibold" : "text-muted"}`}>{u === "cost" ? "Cost" : "Tokens"}</button>)}
          </div>
        }>
          <RankedBars rows={data.stages.map((s) => ({ name: s.stage, value: stageUnit === "cost" ? s.cost : s.input + s.output })).sort((a, b) => b.value - a.value)} format={stageUnit === "cost" ? usd : compact} />
          <details className="mt-4"><summary className="cursor-pointer text-sm text-muted hover:text-ink">See the exact figures</summary><div className="mt-2"><UsageTable usage={{ ...t, stages: data.stages }} caption="All chats in this period" /></div></details>
        </Card>
      </div>
      <section ref={chats} aria-label="Chats" className="scroll-mt-4 rounded-2xl bg-white p-5">
        <div className="mb-4 flex flex-wrap items-center gap-3">
          <div className="mr-auto">
            <h2 className="text-lg font-bold">Chats</h2>
            <p className="text-sm text-muted">{count(rows.length)} of {count(data.conversations.length)}{t.conversations > data.conversations.length && ` latest, ${count(t.conversations)} in all`}. Select one to read it.</p>
          </div>
          <input type="search" value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Search first messages" aria-label="Search chats by first message" className="w-full rounded-full border border-muted/50 px-4 py-2 text-sm sm:w-64" />
        </div>
        <ChatTable key={JSON.stringify([filters, wanted])} rows={rows} onOpen={onOpen} />
      </section>
      {!!chips.length && (
        <div role="status" className="on-dark sticky bottom-3 z-10 mx-auto flex w-fit max-w-full flex-wrap items-center gap-2 rounded-2xl bg-ink px-4 py-2.5 text-sm text-white shadow-lg">
          <span className="font-semibold">{count(rows.length)} {rows.length === 1 ? "chat" : "chats"}</span>
          {chips.map((c) => (
            <button key={c.key} type="button" aria-label={`Remove filter: ${c.text}`} onClick={() => setFilters((f) => ({ ...f, [c.key]: null }))} className="max-w-64 cursor-pointer truncate rounded-full bg-white/15 px-3 py-1 hover:bg-white/25">{c.text} ×</button>
          ))}
          <button type="button" onClick={() => chats.current?.scrollIntoView({ block: "start" })} className="cursor-pointer rounded-full bg-sun px-3 py-1 font-semibold text-ink">View chats</button>
          <button type="button" onClick={() => setFilters(NONE)} className="cursor-pointer px-1 underline">Clear</button>
        </div>
      )}
    </>
  );
}

function Detail({ chat, onClose }: { chat: ConversationDetail; onClose: () => void }) {
  const dialog = useRef<HTMLDialogElement>(null);
  useEffect(() => { dialog.current?.showModal(); }, []);
  const ai = chat.ai_sentiment && RATINGS.find((r) => r.value === chat.ai_sentiment!.rating);
  return (
    <dialog ref={dialog} onClose={onClose} onClick={(e) => { if (e.target === dialog.current) dialog.current.close(); }} aria-label={chat.title} className="slide-in wallpaper m-0 ml-auto h-dvh max-h-none w-full max-w-2xl overflow-y-auto backdrop:bg-ink/50">
      <div className="sticky top-0 z-10 flex items-center justify-between gap-4 bg-pine px-4 py-3 text-white">
        <h2 className="truncate font-semibold">{chat.title}</h2>
        <button type="button" onClick={() => dialog.current?.close()} className="cursor-pointer underline">Close</button>
      </div>
      <div className="space-y-3 p-4">
        <div className="rounded-lg bg-white p-4">
          <UsageTable usage={chat.usage} caption="Estimated cost of this chat" />
          {ai && <p className="mt-3 text-sm">AI Evaluated: <span aria-hidden>{ai.face}</span> {ai.label}. {chat.ai_sentiment!.reason}</p>}
        </div>
        {chat.messages.map((m) => {
          const rated = RATINGS.find((r) => r.value === m.rating);
          return (
            <div key={m.id}>
              <MessageBubble message={m} />
              {!!m.usage?.stages.length && (
                <details className="mt-1 rounded-lg bg-white px-3 py-2 text-sm">
                  <summary className="cursor-pointer text-muted hover:text-ink">Cost of this reply: {usd(m.usage.cost)}</summary>
                  <div className="mt-2"><UsageTable usage={m.usage} caption="Tokens and estimated cost by stage" /></div>
                </details>
              )}
              {rated && <p className="mt-1 text-sm">Human Provided: <span aria-hidden>{rated.face}</span> {rated.label}</p>}
            </div>
          );
        })}
      </div>
    </dialog>
  );
}
