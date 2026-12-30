import type { ConversationSummary } from "./types";

/** Small things kept in this browser: the open chat, the list of chats and unsent drafts. Chats themselves live in the database. */
const OPEN = "alumnx.open";
const LIST = "alumnx.chats";
const draftKey = (chatId: string | null) => `alumnx.draft.${chatId ?? "new"}`;

const put = (key: string, value: string | null) => {
  if (value) localStorage.setItem(key, value);
  else localStorage.removeItem(key);
};

export const openChat = { get: () => localStorage.getItem(OPEN), set: (id: string | null) => put(OPEN, id) };
/** The last known list, shown at once while the current one loads. */
export const chatList = {
  get: (): ConversationSummary[] => {
    try { return JSON.parse(localStorage.getItem(LIST) ?? "[]"); } catch { return []; }
  },
  set: (list: ConversationSummary[]) => put(LIST, list.length ? JSON.stringify(list) : null),
};
export const drafts = {
  get: (chatId: string | null) => localStorage.getItem(draftKey(chatId)) ?? "",
  set: (chatId: string | null, text: string) => put(draftKey(chatId), text),
};
