/** A simple mark in the Alumnx colours. */
export function Logo({ className = "size-10" }: { className?: string }) {
  return (
    <span className={`grid shrink-0 place-items-center rounded-full bg-white ${className}`} aria-hidden>
      <svg viewBox="0 0 24 24" className="size-[62%]">
        <path d="M12 2 2.5 21h5L12 11.5 16.500 21h5z" fill="#0c0c0a" />
        <circle cx="12" cy="13.500" r="3" fill="#f58a5c" />
      </svg>
    </span>
  );
}
