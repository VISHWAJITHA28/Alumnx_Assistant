export type RatingValue = "happy" | "neutral" | "not_happy";

export type StageUsage = { stage: string; model: string; calls: number; input: number; cached: number; output: number; cost: number };
export type Usage = { input: number; output: number; cached: number; cost: number; stages: StageUsage[] };

export type JobCard = {
  title: string;
  company: string;
  location: string;
  url: string;
  match: number;
  parts: { skills: number; experience: number; role: number; location: number };
  matched: string[];
  gaps: string[];
  fit: string;
  advice: string;
};

export type SkillsProfile = {
  headline: string;
  years_experience: number | null;
  roles: string[];
  skills: string[];
  qualifications: string[];
  locations: string[];
};

export type QuotedMessage = { id: string; role: "user" | "assistant"; text: string };

export type Message = {
  id: string;
  role: "user" | "assistant";
  text: string;
  created_at: string;
  attachment?: { name: string; size: number };
  reply_to?: QuotedMessage;
  sources?: { id: string; title: string }[];
  jobs?: JobCard[];
  profile?: SkillsProfile;
  suggestions?: { related?: string[]; programs?: string[] };
  outcome?: string;
  question_type?: string;
  rating?: RatingValue | null;
  usage?: Usage;
};

export type ConversationSummary = { id: string; title: string; updated_at: string };
export type Conversation = { id: string; title: string; messages: Message[]; usage: Usage };

export type ChatEvent =
  | { type: "started"; conversation: { id: string; title: string }; message: Message }
  | { type: "progress"; label: string }
  | { type: "reply"; message: Message; usage: Usage }
  | { type: "error"; message: string };

export type Source = "Human Provided" | "AI Evaluated";
export type RatingCounts = Record<RatingValue, number>;

export type ConversationRow = {
  id: string;
  title: string;
  updated_at: string;
  ratings: RatingCounts;
  source: Source | null;
  reason: string;
  questions: number;
  input: number;
  output: number;
  cost: number;
  days: string[];
  types: string[];
  gaps: string[];
};

export type Dashboard = {
  totals: { conversations: number; questions: number; tokens: number; input: number; output: number; cached: number; cost: number; answered: number; asked: number };
  question_types: { name: string; count: number }[];
  feedback: { by_source: Record<Source, RatingCounts>; rated_chats: number; not_judged: number };
  daily: { day: string; tokens: number; cost: number; questions: number; asked: number; answered: number }[];
  stages: StageUsage[];
  gaps: { topic: string; count: number; example: string; last: string }[];
  conversations: ConversationRow[];
};

export type ConversationDetail = Conversation & { ai_sentiment: { rating: RatingValue; reason: string } | null };
