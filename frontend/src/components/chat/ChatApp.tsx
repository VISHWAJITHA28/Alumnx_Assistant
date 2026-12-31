"use client";

import { Fragment, useCallback, useEffect, useEffectEvent, useRef, useState } from "react";
import { api, ApiError, restoreLink, sendMessage } from "@/lib/api";
import { day } from "@/lib/format";
import { chatList, openChat } from "@/lib/saved";
import type { Conversation, ConversationSummary, Message, QuotedMessage, RatingValue, SkillsProfile } from "@/lib/types";
import { Logo } from "../Logo";
import { Composer } from "./Composer";
import { ProfileCard } from "./JobList";
import { Menu } from "./Menu";
import { MessageBubble } from "./MessageBubble";
import { selectedText, SelectionReply } from "./Quote";
import { Sidebar } from "./Sidebar";

const STARTERS = [
  "What programs do you offer, and what do they cost?",
  "When does the next Accelerator cohort start?",
  "I'm a software engineer. How do I move into AI?",
  "Can you match my resume to jobs?",
];

type Panel = { title: string; body: React.ReactNode } | null;
const READY_CHATS = 4; // the latest chats fetched ahead, so they open at once
const FOLLOW_UPS = [["related", "Ask next"], ["programs", "About our programs"]] as const;
const words = (error: unknown) => (error instanceof ApiError ? error.message : "Something went wrong. Please try again.");

export function ChatApp() {
  const [chats, setChats] = useState<ConversationSummary[]>([]);
  const [activeId, setActiveId] = useState<string | null>(null);
  const [messages, setMessages] = useState<Message[]>([]);
  const [loading, setLoading] = useState(false); // a chat is open but its messages haven't arrived
  const [progress, setProgress] = useState<string | null>(null);
  const [failed, setFailed] = useState<{ note: string; retry: () => void } | null>(null);
  const [stub, setStub] = useState(false);
  const [listOpen, setListOpen] = useState(false);
  const [panel, setPanel] = useState<Panel>(null);
  const [replyTo, setReplyTo] = useState<QuotedMessage | null>(null);
  const [shown, setShown] = useState(0); // counts chats opened, so each gets a fresh message box with its own draft
  const view = useRef(0); // changes when another chat is opened, so late replies don't land in it
  const edits = useRef(0); // changes when the person sends or rates, so an older copy doesn't overwrite it
  const known = useRef(new Map<string, Message[]>()); // chats seen since the page loaded, shown at once when reopened
  const fetching = useRef(new Map<string, Promise<Conversation>>());
  const bottom = useRef<HTMLDivElement>(null);
  const lastMessage = useRef<HTMLDivElement>(null);
  const suggestions = progress || failed ? undefined : messages.at(-1)?.suggestions; // only under the latest reply
  const lastIsReply = messages.at(-1)?.role === "assistant";

  const refreshChats = useCallback(() => api<ConversationSummary[]>("/api/conversations").then((list) => { setChats(list); chatList.set(list); return list; }), []);

  const fetchChat = useCallback((id: string) => {
    const started = fetching.current.get(id);
    if (started) return started;
    const request = api<Conversation>(`/api/conversations/${id}`).finally(() => fetching.current.delete(id));
    fetching.current.set(id, request);
    return request;
  }, []);

  /** Fetches a chat ahead of time. If it fails, opening the chat tries again and explains. */
  const prepare = useCallback(async (id: string) => {
    if (known.current.has(id)) return;
    try {
      const chat = await fetchChat(id);
      if (!known.current.has(id)) known.current.set(id, chat.messages);
    } catch {}
  }, [fetchChat]);

  // After a refresh, come back to the chat that was open.
  const resume = useEffectEvent((list: ConversationSummary[]) => {
    const last = openChat.get();
    if (view.current === 0 && !messages.length) {
      if (list.some((c) => c.id === last)) void open(last!);
      else setShown(1);
    }
  });

  const start = useEffectEvent(async () => {
    const saved = location.hash.includes("restore=") ? [] : chatList.get(); // a private link brings another list
    if (saved.length) {
      setChats(saved);
      if (saved.some((c) => c.id === openChat.get())) resume(saved);
    }
    const list = await refreshChats();
    if (view.current === 1 && !list.some((c) => c.id === openChat.get())) startNew(); // deleted on another device
    else resume(list);
    for (const chat of list.slice(0, READY_CHATS)) await prepare(chat.id);
  });

  useEffect(() => {
    const run = async () => {
      try { await start(); } catch (e) { setFailed({ note: words(e), retry: () => location.reload() }); }
    };
    void run();
    api<{ stub_mode: boolean }>("/api/health").then((h) => setStub(h.stub_mode), () => {});
  }, []);

  useEffect(() => {
    if (activeId && messages.length) known.current.set(activeId, messages);
  }, [activeId, messages]);

  useEffect(() => {
    // A new reply is read from its first line, which matters for long job lists.
    const target = lastIsReply && !progress && !failed ? lastMessage.current : bottom.current;
    target?.scrollIntoView({ block: target === bottom.current ? "end" : "start" });
  }, [messages.length, lastIsReply, progress, failed, shown]);

  /** Shows a chat at once. Without `ready` messages, a placeholder stays until they arrive. */
  function show(id: string | null, ready?: Message[]) {
    setActiveId(id);
    openChat.set(id);
    setLoading(id !== null && !ready);
    setShown((n) => n + 1);
    setReplyTo(null);
    setMessages(ready ?? []);
    setProgress(null);
    setFailed(null);
    setPanel(null);
    setListOpen(false);
  }

  function startNew() {
    view.current++;
    show(null);
  }

  async function open(id: string) {
    const mine = ++view.current;
    const before = edits.current;
    show(id, known.current.get(id));
    try {
      const chat = await fetchChat(id);
      if (mine !== view.current || before !== edits.current) return;
      setMessages(chat.messages);
      setLoading(false);
      await waitForReply(chat, mine);
    } catch (e) {
      if (mine === view.current) setFailed({ note: words(e), retry: () => open(id) });
    }
  }

  /** The page was closed while a reply was being written. The server finishes and saves it, so pick it up. */
  async function waitForReply(chat: Conversation, mine: number) {
    const last = chat.messages.at(-1);
    const unanswered = (c: Conversation) => c.messages.at(-1)?.role === "user";
    if (!last || !unanswered(chat) || Date.now() - Date.parse(last.created_at) > 90_000) return;
    setProgress("Finishing the reply");
    for (let tries = 0; tries < 25; tries++) {
      await new Promise((done) => setTimeout(done, 2500));
      if (mine !== view.current) return;
      const latest = await api<Conversation>(`/api/conversations/${chat.id}`);
      if (mine !== view.current) return;
      if (!unanswered(latest)) {
        setMessages(latest.messages);
        setProgress(null);
        return;
      }
    }
    setProgress(null);
    setFailed({ note: "That reply didn't arrive.", retry: () => open(chat.id) });
  }

  const reply = useCallback((id: string, part?: string) => {
    const message = messages.find((m) => m.id === id);
    if (!message) return;
    const text = part ?? selectedText(id)?.text ?? (message.text.replaceAll("**", "") || message.attachment?.name || "");
    setReplyTo({ id, role: message.role, text: text.slice(0, 500) });
  }, [messages]);

  const jump = useCallback((id: string) => {
    const target = document.querySelector<HTMLElement>(`[data-message="${id}"]`);
    target?.scrollIntoView({ block: "center" });
    target?.animate([{ boxShadow: "0 0 0 4px #ffc82c" }, { boxShadow: "0 0 0 4px transparent" }], { duration: 1600 });
  }, []);

  async function send(text: string, file: File | null, quoted: QuotedMessage | null = null) {
    const mine = view.current;
    const here = () => mine === view.current;
    const draft: Message = {
      id: crypto.randomUUID(), role: "user", text, created_at: new Date().toISOString(),
      attachment: file ? { name: file.name, size: file.size } : undefined, reply_to: quoted ?? undefined,
    };
    edits.current++;
    let sentId = draft.id; // replaced by the saved message's id, so it can be replied to
    setFailed(null);
    setReplyTo(null);
    setMessages((m) => [...m, draft]);
    setProgress(file ? "Sending your resume" : "Sending");
    let finished = false;
    const fail = (note: string) => {
      finished = true;
      if (!here()) return;
      setFailed({ note, retry: () => { setMessages((m) => m.filter((x) => x.id !== sentId)); void send(text, file, quoted); } });
    };
    try {
      await sendMessage({ text, conversationId: activeId, file, replyTo: quoted }, (event) => {
        if (event.type === "reply") finished = true;
        if (event.type === "error") fail(event.message);
        if (!here()) return;
        if (event.type === "started") {
          setActiveId(event.conversation.id);
          openChat.set(event.conversation.id);
          sentId = event.message.id;
          setMessages((m) => m.map((x) => (x.id === draft.id ? event.message : x)));
        }
        if (event.type === "progress") setProgress(event.label);
        if (event.type === "reply") {
          setMessages((m) => [...m, event.message]);
          setProgress(null);
        }
      });
      if (!finished) fail("The connection dropped before the reply arrived.");
    } catch (e) {
      if (!finished) fail(words(e));
    }
    if (here()) setProgress(null);
    refreshChats().catch(() => {});
  }

  const rate = useCallback(async (id: string, rating: RatingValue | null) => {
    edits.current++;
    let before: { rating: Message["rating"] } | null = null;
    const set = (value: Message["rating"]) =>
      setMessages((all) => all.map((m) => {
        if (m.id !== id) return m;
        before ??= { rating: m.rating };
        return { ...m, rating: value };
      }));
    set(rating);
    try {
      await api(`/api/messages/${id}/rating`, { method: "PUT", body: JSON.stringify({ rating }) });
    } catch {
      if (before) set((before as { rating: Message["rating"] }).rating);
    }
  }, []);

  async function showProfile() {
    try {
      const profile = await api<SkillsProfile | null>("/api/profile");
      setPanel({
        title: "Saved profile",
        body: profile ? (
          <>
            <ProfileCard profile={profile} />
            <p className="text-sm text-muted">Built from your last resume and used to match jobs. The resume file itself is not kept.</p>
            <button type="button" onClick={deleteProfile} className="mt-3 cursor-pointer rounded-full border border-unhappy px-4 py-2 text-sm font-medium text-unhappy hover:bg-unhappy hover:text-white">Delete saved profile</button>
          </>
        ) : <p>Nothing is saved yet. Attach your resume in a chat to build a profile.</p>,
      });
    } catch (e) {
      setPanel({ title: "Saved profile", body: <p>{words(e)}</p> });
    }
  }

  async function deleteProfile() {
    try {
      await api("/api/profile", { method: "DELETE" });
      known.current.clear(); // other chats may still show the profile
      setMessages((all) => all.map((m) => ({ ...m, profile: undefined })));
      setPanel({ title: "Saved profile", body: <p>Your saved profile has been deleted.</p> });
    } catch (e) {
      setPanel({ title: "Saved profile", body: <p>{words(e)}</p> });
    }
  }

  async function shareAccess() {
    try {
      const link = await restoreLink();
      setPanel({
        title: "Open on another device",
        body: (
          <>
            <p className="mb-2 text-sm">Open this private link on your other device to see the same chats. Anyone who has it can read them, so don&apos;t share it.</p>
            <input readOnly value={link} aria-label="Private link" onFocus={(e) => e.target.select()} className="w-full rounded border border-line bg-panel px-3 py-2 text-sm" />
          </>
        ),
      });
    } catch (e) {
      setPanel({ title: "Open on another device", body: <p>{words(e)}</p> });
    }
  }

  async function deleteChat() {
    if (!activeId || !confirm("Delete this chat? This can't be undone.")) return;
    try {
      await api(`/api/conversations/${activeId}`, { method: "DELETE" });
      known.current.delete(activeId);
      startNew();
      await refreshChats();
    } catch (e) {
      setPanel({ title: "Delete chat", body: <p>{words(e)}</p> });
    }
  }

  return (
    <div className="flex h-dvh overflow-hidden">
      <Sidebar chats={chats} activeId={activeId} open={listOpen} onOpen={open} onAim={prepare} onNew={startNew} onClose={() => setListOpen(false)} />
      <main className="relative flex min-w-0 flex-1 flex-col wallpaper">
        <header className="on-dark flex h-16 shrink-0 items-center gap-3 bg-pine px-3 text-white sm:px-4">
          <button type="button" aria-label="Show chats" onClick={() => setListOpen(true)} className="grid size-11 cursor-pointer place-items-center rounded-full hover:bg-white/10 md:hidden">
            <svg viewBox="0 0 24 24" className="size-6" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden><path d="M4 7h16M4 12h16M4 17h10" /></svg>
          </button>
          <Logo />
          <div className="min-w-0 flex-1 leading-tight">
            <h1 className="truncate font-semibold">Alumnx AI Labs assistant</h1>
            <p className="truncate text-sm text-white/80">{progress ? "typing…" : "online"}</p>
          </div>
          <Menu items={[
            { label: "Saved profile", onSelect: showProfile },
            { label: "Open on another device", onSelect: shareAccess },
            { label: "Delete this chat", disabled: !activeId || progress !== null, onSelect: deleteChat },
          ]} />
        </header>
        {stub && <p className="bg-sun px-4 py-1.5 text-center text-sm font-medium">Demo mode: replies are stand-ins and the jobs are samples.</p>}
        {panel && (
          <section aria-label={panel.title} className="border-b border-line bg-white px-4 py-3 sm:px-6">
            <div className="mb-2 flex items-center justify-between">
              <h2 className="font-semibold">{panel.title}</h2>
              <button type="button" onClick={() => setPanel(null)} className="cursor-pointer text-sm text-muted underline hover:text-ink">Close</button>
            </div>
            <div className="max-w-xl">{panel.body}</div>
          </section>
        )}
        <div className="min-h-0 flex-1 overflow-y-auto px-3 py-4 sm:px-6" aria-live="polite">
          <div className="mx-auto flex max-w-4xl flex-col gap-3">
            {loading && !failed && (
              <div role="status" className="flex flex-col gap-3">
                <span className="sr-only">Opening the chat</span>
                {["ml-auto h-11 w-1/2", "mr-auto h-28 w-3/4", "ml-auto h-11 w-2/5"].map((shape) => <div key={shape} aria-hidden className={`rounded-xl bg-white/70 motion-safe:animate-pulse ${shape}`} />)}
              </div>
            )}
            {!messages.length && !failed && !loading && (
              <div className="mr-auto max-w-[92%] sm:max-w-[78%]">
                <div className="rounded-xl rounded-tl-sm bg-white px-3 py-2 shadow-xs">
                  <p>Hello! Ask me about Alumnx programs, fees and dates, or how to build a career in AI.</p>
                  <p className="mt-2">You can also attach your resume as a PDF or Word file, and I&apos;ll find jobs that fit.</p>
                  <p className="mt-2 text-sm text-muted">This is a demo: chats also appear on its open analytics dashboard, so please leave out private details.</p>
                </div>
                <ul className="mt-3 flex flex-col items-start gap-2">
                  {STARTERS.map((s) => (
                    <li key={s}>
                      <button type="button" disabled={progress !== null} onClick={() => send(s, null)} className="cursor-pointer rounded-2xl border border-pine/40 bg-white/60 px-4 py-2 text-left text-pine hover:bg-white">{s}</button>
                    </li>
                  ))}
                </ul>
              </div>
            )}
            {messages.map((m, i) => (
              <Fragment key={m.id}>
                {(i === 0 || day(m.created_at) !== day(messages[i - 1].created_at)) && (
                  <p className="mx-auto rounded-lg bg-white/80 px-3 py-1 text-xs text-muted">{day(m.created_at)}</p>
                )}
                {i > 0 && m.role === "user" && <hr className="my-2 border-pine/20" />}
                <div ref={i === messages.length - 1 ? lastMessage : undefined} className="flex scroll-mt-4 flex-col">
                  <MessageBubble message={m} onRate={rate} onReply={reply} onJump={jump} />
                </div>
              </Fragment>
            ))}
            {suggestions && (
              <div className="flex max-w-full flex-col gap-3 sm:max-w-[78%]">
                {FOLLOW_UPS.map(([kind, title]) => !!suggestions[kind]?.length && (
                  <section key={kind} aria-label={title}>
                    <h2 className="mb-1.5 text-sm font-medium text-muted">{title}</h2>
                    <ul className="flex flex-wrap gap-2">
                      {suggestions[kind].map((q) => (
                        <li key={q}><button type="button" onClick={() => send(q, null)} className="cursor-pointer rounded-2xl border border-pine/40 bg-white/60 px-3.5 py-1.5 text-left text-sm text-pine hover:bg-white">{q}</button></li>
                      ))}
                    </ul>
                  </section>
                ))}
              </div>
            )}
            {progress && (
              <div className="mr-auto flex items-center gap-3 rounded-xl rounded-tl-sm bg-white px-3 py-2.5 text-muted shadow-xs" role="status">
                <span className="flex gap-1" aria-hidden>
                  {[0, 0.2, 0.4].map((d) => <span key={d} className="typing-dot size-1.5 rounded-full bg-pine" style={{ animationDelay: `${d}s` }} />)}
                </span>
                {progress}
              </div>
            )}
            {failed && (
              <div role="alert" className="mr-auto rounded-xl border border-unhappy/40 bg-white px-3 py-2">
                <p>{failed.note}</p>
                <button type="button" onClick={failed.retry} className="mt-1 cursor-pointer font-medium text-pine underline">Try again</button>
              </div>
            )}
            <div ref={bottom} />
          </div>
        </div>
        <div className="mx-auto w-full max-w-4xl"><Composer key={shown} busy={progress !== null || loading} chatId={activeId} restoreDraft={shown > 0} replyTo={replyTo} onCancelReply={() => setReplyTo(null)} onSend={(text, file) => send(text, file, replyTo)} /></div>
      </main>
      <SelectionReply onReply={reply} />
    </div>
  );
}
