"use client";

import { useEffect, useState } from "react";
import type { QuotedMessage } from "@/lib/types";

/** The earlier message a reply refers to. */
export function Quote({ quoted, onJump }: { quoted: QuotedMessage; onJump?: () => void }) {
  const body = (
    <>
      <span className="block text-xs font-semibold text-pine">{quoted.role === "user" ? "You" : "Alumnx assistant"}</span>
      <span className="line-clamp-2 text-sm break-words text-muted">{quoted.text}</span>
    </>
  );
  const look = "block w-full rounded-lg border-l-4 border-pine bg-ink/5 px-3 py-1.5 text-left";
  return onJump ? <button type="button" onClick={onJump} title="Go to this message" className={`${look} mb-1.5 cursor-pointer hover:bg-ink/10`}>{body}</button> : <div className={look}>{body}</div>;
}

export function ReplyIcon() {
  return <svg viewBox="0 0 24 24" className="size-4" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden><path d="M10 6 4 11.500l6 5.500M4 11.500h9c4 0 6.500 2 7 6.500" /></svg>;
}

/** The text selected inside one message, or null. */
export function selectedText(within?: string): { id: string; text: string; box: DOMRect } | null {
  const selection = window.getSelection();
  const text = selection?.toString().trim();
  if (!selection || !text || !selection.rangeCount) return null;
  const holder = (node: Node | null) => (node instanceof Element ? node : node?.parentElement)?.closest<HTMLElement>("[data-message]");
  const message = holder(selection.anchorNode);
  if (!message || message !== holder(selection.focusNode)) return null;
  const id = message.dataset.message!;
  return within && within !== id ? null : { id, text, box: selection.getRangeAt(0).getBoundingClientRect() };
}

/** Select words in any message and this button appears, to answer just that part. */
export function SelectionReply({ onReply }: { onReply: (id: string, text: string) => void }) {
  const [found, setFound] = useState<ReturnType<typeof selectedText>>(null);
  useEffect(() => {
    let timer: ReturnType<typeof setTimeout>;
    const look = () => { clearTimeout(timer); timer = setTimeout(() => setFound(selectedText()), 200); };
    document.addEventListener("selectionchange", look);
    document.addEventListener("scroll", look, true);
    return () => {
      clearTimeout(timer);
      document.removeEventListener("selectionchange", look);
      document.removeEventListener("scroll", look, true);
    };
  }, []);
  if (!found) return null;
  // Below the words, because phones show their own copy menu above them.
  const top = Math.min(found.box.bottom + 8, window.innerHeight - 120);
  const left = Math.min(Math.max(found.box.left + found.box.width / 2, 90), window.innerWidth - 90);
  return (
    <button
      type="button"
      onMouseDown={(e) => e.preventDefault()}
      onClick={() => { onReply(found.id, found.text); window.getSelection()?.removeAllRanges(); setFound(null); }}
      style={{ top, left }}
      className="fixed z-20 flex -translate-x-1/2 cursor-pointer items-center gap-2 rounded-full bg-ink px-4 py-2 text-sm font-medium text-white shadow-lg hover:bg-pine-dark"
    >
      <ReplyIcon /> Reply to this
    </button>
  );
}
