/** Small things kept in this browser: the open chat and unsent drafts. Chats themselves live in the database. */
const OPEN = "alumnx.open";
const draftKey = (chatId: string | null) => `alumnx.draft.${chatId ?? "new"}`;

const put = (key: string, value: string | null) => {
  if (value) localStorage.setItem(key, value);
  else localStorage.removeItem(key);
};

export const openChat = { get: () => localStorage.getItem(OPEN), set: (id: string | null) => put(OPEN, id) };
export const drafts = {
  get: (chatId: string | null) => localStorage.getItem(draftKey(chatId)) ?? "",
  set: (chatId: string | null, text: string) => put(draftKey(chatId), text),
};
