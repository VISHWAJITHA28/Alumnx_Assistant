import { useEffect, useRef, useState } from "react";

export type MenuItem = { label: string; onSelect: () => void; disabled?: boolean };

export function Menu({ items }: { items: MenuItem[] }) {
  const [open, setOpen] = useState(false);
  const root = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const close = (e: Event) => {
      if (e instanceof KeyboardEvent ? e.key === "Escape" : !root.current?.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener("pointerdown", close);
    document.addEventListener("keydown", close);
    return () => {
      document.removeEventListener("pointerdown", close);
      document.removeEventListener("keydown", close);
    };
  }, [open]);

  return (
    <div ref={root} className="relative">
      <button type="button" aria-label="More options" aria-expanded={open} onClick={() => setOpen(!open)} className="grid size-11 cursor-pointer place-items-center rounded-full hover:bg-white/10">
        <svg viewBox="0 0 24 24" className="size-6" fill="currentColor" aria-hidden><circle cx="12" cy="5" r="2" /><circle cx="12" cy="12" r="2" /><circle cx="12" cy="19" r="2" /></svg>
      </button>
      {open && (
        <ul className="absolute top-12 right-0 z-30 w-64 rounded-lg bg-white py-1 text-ink shadow-lg">
          {items.map((item) => (
            <li key={item.label}>
              <button type="button" disabled={item.disabled} onClick={() => { setOpen(false); item.onSelect(); }} className="w-full cursor-pointer px-4 py-2.5 text-left hover:bg-panel disabled:cursor-default disabled:text-muted disabled:hover:bg-white">
                {item.label}
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
