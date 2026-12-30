import type { RatingValue } from "./types";

export const RATINGS: { value: RatingValue; label: string; face: string; bar: string }[] = [
  { value: "happy", label: "Happy", face: "🙂", bar: "bg-happy" },
  { value: "neutral", label: "Neutral", face: "😐", bar: "bg-neutral" },
  { value: "not_happy", label: "Not happy", face: "🙁", bar: "bg-unhappy" },
];

export const time = (iso: string) => new Date(iso).toLocaleTimeString("en-IN", { hour: "numeric", minute: "2-digit" });

export function day(iso: string): string {
  const date = new Date(iso);
  const today = new Date();
  const yesterday = new Date(today.getFullYear(), today.getMonth(), today.getDate() - 1);
  if (date.toDateString() === today.toDateString()) return "Today";
  if (date.toDateString() === yesterday.toDateString()) return "Yesterday";
  return date.toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" });
}

/** "2026-12-29" to "29 Dec", without a time zone shift. */
export const shortDay = (value: string) =>
  new Date(`${value}T00:00:00`).toLocaleDateString("en-IN", { day: "numeric", month: "short" });

export const count = (n: number) => n.toLocaleString("en-IN");

export const compact = (n: number) => (n < 10_000 ? count(n) : Intl.NumberFormat("en", { notation: "compact", maximumFractionDigits: 1 }).format(n));

/** Small costs need more decimals, or every reply would read $0.00. */
export function usd(n: number): string {
  if (n === 0) return "$0";
  return `$${n.toFixed(n >= 1 ? 2 : n >= 0.01 ? 3 : 5)}`;
}

export const fileSize = (bytes: number) => (bytes < 1024 * 1024 ? `${Math.max(1, Math.round(bytes / 1024))} KB` : `${(bytes / 1024 / 1024).toFixed(1)} MB`);
