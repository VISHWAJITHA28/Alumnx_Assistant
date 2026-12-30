import { memo } from "react";
import { fileSize, RATINGS, time } from "@/lib/format";
import type { Message, RatingValue } from "@/lib/types";
import { RichText } from "../RichText";
import { JobList, ProfileCard } from "./JobList";
import { Quote, ReplyIcon } from "./Quote";

type Props = {
  message: Message;
  onRate?: (id: string, rating: RatingValue | null) => void;
  onReply?: (id: string) => void;
  onJump?: (id: string) => void;
};

export const MessageBubble = memo(function MessageBubble({ message, onRate, onReply, onJump }: Props) {
  const quoted = message.reply_to;
  const quote = quoted && <Quote quoted={quoted} onJump={onJump && (() => onJump(quoted.id))} />;
  if (message.role === "user") {
    return (
      <div className="ml-auto flex max-w-[88%] items-center gap-1 sm:max-w-[72%]">
      {onReply && (
        <button type="button" aria-label="Reply to this message" title="Reply" onMouseDown={(e) => e.preventDefault()} onClick={() => onReply(message.id)} className="grid size-9 shrink-0 cursor-pointer place-items-center rounded-full bg-white/70 text-muted hover:bg-white hover:text-ink"><ReplyIcon /></button>
      )}
      <div data-message={message.id} className="ml-auto min-w-0 rounded-xl rounded-tr-sm bg-sent px-3 py-2 shadow-xs">
        {quote}
        {message.attachment && (
          <div className="mb-1 flex items-center gap-3 rounded-lg bg-ink/5 px-3 py-2">
            <span className="rounded bg-unhappy px-1.5 py-1 text-xs font-bold text-white">{message.attachment.name.split(".").pop()?.toUpperCase()}</span>
            <span className="min-w-0">
              <span className="block truncate font-medium">{message.attachment.name}</span>
              <span className="text-xs text-muted">{fileSize(message.attachment.size)}</span>
            </span>
          </div>
        )}
        {message.text && <p className="break-words whitespace-pre-wrap">{message.text}</p>}
        <p className="mt-0.5 text-right text-xs text-muted">
          {time(message.created_at)} <span className="text-[#1a7fc4]" aria-label="Delivered">✓✓</span>
        </p>
      </div>
      </div>
    );
  }
  return (
    <div className="mr-auto max-w-[92%] sm:max-w-[78%]">
      <div data-message={message.id} className="rounded-xl rounded-tl-sm bg-white px-3 py-2 shadow-xs">
        {message.profile && <ProfileCard profile={message.profile} />}
        <RichText text={message.text} />
        {message.jobs && <JobList jobs={message.jobs} />}
        {!!message.sources?.length && (
          <p className="mt-2 text-xs text-muted">From the Knowledge Base: {message.sources.map((s) => s.title).join("; ")}</p>
        )}
        <p className="mt-0.5 text-right text-xs text-muted">{time(message.created_at)}</p>
      </div>
      {onRate && <Feedback message={message} onRate={onRate} onReply={onReply} />}
    </div>
  );
});

function Feedback({ message, onRate, onReply }: { message: Message; onRate: NonNullable<Props["onRate"]>; onReply: Props["onReply"] }) {
  return (
    <div role="group" aria-label="Reply to or rate this message" className="mt-1 flex flex-wrap gap-1">
      {onReply && (
        <button type="button" onMouseDown={(e) => e.preventDefault()} onClick={() => onReply(message.id)} className="flex cursor-pointer items-center gap-1 sm:mr-1 rounded-full bg-white/90 px-2 py-1 text-xs font-medium sm:px-2.5 text-pine hover:bg-white"><ReplyIcon /> Reply</button>
      )}
      {RATINGS.map((r) => {
        const chosen = message.rating === r.value;
        return (
          <button
            key={r.value}
            type="button"
            aria-pressed={chosen}
            onClick={() => onRate(message.id, chosen ? null : r.value)}
            className={`cursor-pointer rounded-full px-2 py-1 text-xs sm:px-2.5 ${chosen ? "bg-pine text-white" : "bg-white/90 text-muted hover:bg-white hover:text-ink"}`}
          >
            <span aria-hidden>{r.face}</span> {r.label}
          </button>
        );
      })}
    </div>
  );
}
