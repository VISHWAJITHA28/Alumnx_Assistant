import { chatList } from "./saved";
import type { ChatEvent, QuotedMessage } from "./types";

const BASE = (process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000").replace(/\/$/, "");
const GUEST_KEY = "alumnx.guest";
const ADMIN_KEY = "alumnx.admin";

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

async function request(path: string, token: string | null, init: RequestInit = {}): Promise<Response> {
  const headers = new Headers(init.headers);
  if (token) headers.set("Authorization", `Bearer ${token}`);
  if (typeof init.body === "string") headers.set("Content-Type", "application/json");
  let response: Response;
  try {
    response = await fetch(BASE + path, { ...init, headers });
  } catch {
    throw new ApiError(0, "Can't reach the assistant. Check your connection and try again.");
  }
  if (!response.ok) {
    const detail = await response.json().then((b) => b.detail, () => null);
    throw new ApiError(response.status, typeof detail === "string" ? detail : "Something went wrong. Please try again.");
  }
  return response;
}

const parse = async <T,>(response: Response): Promise<T> => (response.status === 204 ? (undefined as T) : response.json());

// Guests: a signed token kept in this browser decides which chats belong to it.

let creating: Promise<string> | null = null;

async function guestToken(): Promise<string> {
  const restored = new URLSearchParams(location.hash.slice(1)).get("restore");
  if (restored) {
    if (restored !== localStorage.getItem(GUEST_KEY)) chatList.set([]); // the saved list belongs to someone else
    localStorage.setItem(GUEST_KEY, restored);
    history.replaceState(null, "", location.pathname);
  }
  const saved = localStorage.getItem(GUEST_KEY);
  if (saved) return saved;
  creating ??= request("/api/guest", null, { method: "POST" })
    .then((r) => parse<{ token: string }>(r))
    .then(({ token }) => {
      localStorage.setItem(GUEST_KEY, token);
      return token;
    })
    .finally(() => (creating = null));
  return creating;
}

async function asGuest(path: string, init?: RequestInit): Promise<Response> {
  try {
    return await request(path, await guestToken(), init);
  } catch (error) {
    if (!(error instanceof ApiError) || error.status !== 401) throw error;
    localStorage.removeItem(GUEST_KEY); // the token is no longer valid, so start afresh
    chatList.set([]);
    return request(path, await guestToken(), init);
  }
}

export const api = async <T,>(path: string, init?: RequestInit) => parse<T>(await asGuest(path, init));

export const restoreLink = async () => `${location.origin}/#restore=${encodeURIComponent(await guestToken())}`;

export async function sendMessage(
  input: { text: string; conversationId: string | null; file: File | null; replyTo: QuotedMessage | null },
  onEvent: (event: ChatEvent) => void,
): Promise<void> {
  const form = new FormData();
  form.set("message", input.text);
  if (input.conversationId) form.set("conversation_id", input.conversationId);
  if (input.file) form.set("file", input.file);
  if (input.replyTo) {
    form.set("reply_to", input.replyTo.id);
    form.set("quote", input.replyTo.text);
  }
  const response = await asGuest("/api/chat", { method: "POST", body: form });
  const reader = response.body!.pipeThrough(new TextDecoderStream()).getReader();
  let buffer = "";
  for (;;) {
    const { done, value } = await reader.read();
    if (done) return;
    buffer += value;
    const events = buffer.split("\n\n");
    buffer = events.pop()!;
    for (const event of events) if (event.startsWith("data: ")) onEvent(JSON.parse(event.slice(6)));
  }
}

// Dashboard: the token lasts for this browser tab only.

export const isAdmin = () => sessionStorage.getItem(ADMIN_KEY) !== null;

export async function adminLogin(password: string): Promise<void> {
  const { token } = await parse<{ token: string }>(
    await request("/api/admin/login", null, { method: "POST", body: JSON.stringify({ password }) }),
  );
  sessionStorage.setItem(ADMIN_KEY, token);
}

export async function adminApi<T>(path: string, init?: RequestInit): Promise<T> {
  try {
    return await parse<T>(await request(path, sessionStorage.getItem(ADMIN_KEY), init));
  } catch (error) {
    if (error instanceof ApiError && error.status === 401) sessionStorage.removeItem(ADMIN_KEY);
    throw error;
  }
}
