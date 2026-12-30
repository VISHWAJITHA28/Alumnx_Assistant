import { day } from "@/lib/format";
import type { ConversationSummary } from "@/lib/types";

type Props = {
  chats: ConversationSummary[];
  activeId: string | null;
  open: boolean;
  onOpen: (id: string) => void;
  onAim: (id: string) => void;
  onNew: () => void;
  onClose: () => void;
};

export function Sidebar({ chats, activeId, open, onOpen, onAim, onNew, onClose }: Props) {
  return (
    <>
      {open && <button type="button" aria-label="Close chat list" onClick={onClose} className="fixed inset-0 z-10 bg-ink/40 md:hidden" />}
      <nav aria-label="Your chats" className={`${open ? "flex" : "hidden"} fixed inset-y-0 left-0 z-20 w-80 max-w-[85vw] flex-col border-r border-line bg-white md:static md:flex`}>
        <div className="flex h-16 shrink-0 items-center justify-between px-4">
          <h2 className="text-xl font-bold">Chats</h2>
          <button type="button" onClick={onNew} className="cursor-pointer rounded-full bg-sun px-4 py-2 text-sm font-semibold hover:brightness-95">New chat</button>
        </div>
        <ul className="min-h-0 flex-1 divide-y divide-line overflow-y-auto border-t border-line">
          {chats.map((c) => (
            <li key={c.id}>
              <button
                type="button"
                onClick={() => onOpen(c.id)}
                onPointerEnter={() => onAim(c.id)}
                onFocus={() => onAim(c.id)}
                aria-current={c.id === activeId || undefined}
                className={`flex w-full cursor-pointer items-baseline gap-3 px-4 py-3 text-left ${c.id === activeId ? "bg-wall" : "hover:bg-panel"}`}
              >
                <span className="min-w-0 flex-1 truncate">{c.title}</span>
                <span className="shrink-0 text-xs text-muted">{day(c.updated_at)}</span>
              </button>
            </li>
          ))}
          {!!chats.length && <li aria-hidden />}
          {!chats.length && <li className="px-4 py-3 text-sm text-muted">Your chats will be kept here, so you can come back to them.</li>}
        </ul>
      </nav>
    </>
  );
}
