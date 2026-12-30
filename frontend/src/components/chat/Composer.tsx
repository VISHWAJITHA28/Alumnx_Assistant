import { useEffect, useRef, useState } from "react";
import { fileSize } from "@/lib/format";
import { drafts } from "@/lib/saved";
import type { QuotedMessage } from "@/lib/types";
import { Quote } from "./Quote";

const MAX_BYTES = 4 * 1024 * 1024;

type Props = {
  busy: boolean;
  chatId: string | null;
  restoreDraft: boolean;
  replyTo: QuotedMessage | null;
  onCancelReply: () => void;
  onSend: (text: string, file: File | null) => void;
};

export function Composer({ busy, chatId, restoreDraft, replyTo, onCancelReply, onSend }: Props) {
  const [text, setText] = useState(() => (restoreDraft ? drafts.get(chatId) : ""));
  const [file, setFile] = useState<File | null>(null);
  const [problem, setProblem] = useState("");
  const picker = useRef<HTMLInputElement>(null);
  const field = useRef<HTMLTextAreaElement>(null);
  const ready = !busy && (text.trim() || file);

  useEffect(() => { if (replyTo) field.current?.focus(); }, [replyTo]);

  function choose(chosen: File | undefined) {
    if (!chosen) return;
    if (!/\.(pdf|docx)$/i.test(chosen.name)) return setProblem("Choose a PDF or Word (.docx) file.");
    if (chosen.size > MAX_BYTES) return setProblem("That file is over 4 MB. Choose a smaller one.");
    setProblem("");
    setFile(chosen);
  }

  function submit() {
    if (!ready) return;
    onSend(text.trim(), file);
    setText("");
    drafts.set(chatId, "");
    setFile(null);
  }

  return (
    <form
      className="px-3 pt-2 pb-3 sm:px-6"
      onSubmit={(e) => { e.preventDefault(); submit(); }}
      onDragOver={(e) => e.preventDefault()}
      onDrop={(e) => { e.preventDefault(); choose(e.dataTransfer.files[0]); }}
    >
      {problem && <p role="alert" className="mb-2 text-sm text-unhappy">{problem}</p>}
      {replyTo && (
        <div className="mb-2 flex items-start gap-2 rounded-xl bg-white p-2 shadow-xs">
          <div className="min-w-0 flex-1"><Quote quoted={replyTo} /></div>
          <button type="button" onClick={onCancelReply} aria-label="Cancel reply" className="grid size-9 shrink-0 cursor-pointer place-items-center rounded-full text-xl text-muted hover:bg-panel hover:text-ink">×</button>
        </div>
      )}
      {file && (
        <div className="mb-2 flex w-fit max-w-full items-center gap-3 rounded-lg bg-white px-3 py-2 text-sm">
          <span className="truncate font-medium">{file.name}</span>
          <span className="shrink-0 text-muted">{fileSize(file.size)}</span>
          <button type="button" onClick={() => setFile(null)} className="cursor-pointer text-muted underline hover:text-ink">Remove</button>
        </div>
      )}
      <div className="flex items-end gap-2">
        <div className="flex min-w-0 flex-1 items-end rounded-3xl bg-white shadow-xs focus-within:ring-2 focus-within:ring-pine">
          <label htmlFor="message" className="sr-only">Message</label>
          <textarea
            id="message"
            ref={field}
            value={text}
            maxLength={2000}
            rows={1}
            placeholder={replyTo ? "Write your reply" : file ? "Add a note, or just send" : "Type a message"}
            onChange={(e) => { setText(e.target.value); drafts.set(chatId, e.target.value); }}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); submit(); }
              if (e.key === "Escape" && replyTo) onCancelReply();
            }}
            className="field-sizing-content max-h-36 min-h-12 min-w-0 flex-1 resize-none bg-transparent py-3 pl-5 outline-none"
          />
          <input ref={picker} type="file" accept=".pdf,.docx" className="hidden" onChange={(e) => { choose(e.target.files?.[0]); e.target.value = ""; }} />
          <button type="button" onClick={() => picker.current?.click()} aria-label="Attach your resume" title="Attach your resume" className="grid size-12 shrink-0 cursor-pointer place-items-center rounded-full text-muted hover:text-ink">
            <svg viewBox="0 0 24 24" className="size-6" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden>
              <path d="m20 11-8.500 8.500a5.500 5.500 0 0 1-7.800-7.800l8.800-8.700a3.700 3.700 0 0 1 5.200 5.200l-8.700 8.700a1.800 1.800 0 0 1-2.600-2.600l7.900-7.800" />
            </svg>
          </button>
        </div>
        <button type="submit" disabled={!ready} aria-label="Send" className="grid size-12 shrink-0 cursor-pointer place-items-center rounded-full bg-pine text-white hover:bg-pine-dark disabled:cursor-default disabled:opacity-50">
          <svg viewBox="0 0 24 24" className="ml-0.5 size-6" fill="currentColor" aria-hidden><path d="M3 20.500V14l8-2-8-2V3.500L22 12z" /></svg>
        </button>
      </div>
    </form>
  );
}
