// The shapes the backend returns (backend/app/schemas). Only what the
// interface reads.

export type Role = "owner" | "admin" | "member" | "viewer";

export type Organization = {
  id: string;
  name: string;
  slug: string;
  status: string;
  /** The signed-in person's own role in it (list of organizations only). */
  role?: Role;
  /** Days each person's questions are kept; 0 keeps none. */
  history_retention_days?: number;
};

export const RETENTION_DAYS = [0, 30, 90, 365] as const;
export type RetentionDays = (typeof RETENTION_DAYS)[number];

export type HistoryItem = {
  id: string;
  question: string;
  abstained: boolean;
  created_at: string;
};

export type HistoryEntry = {
  id: string;
  question: string;
  /** null when a cited document can no longer be read. */
  answer: string | null;
  abstained: boolean;
  verified: boolean;
  language: string;
  created_at: string;
  sources: AnswerSource[];
  hidden: boolean;
  /** A cited document changed since this answer. */
  outdated: boolean;
};

export type Membership = {
  id: string;
  organization_id: string;
  user_id: string;
  role: Role;
  is_active: boolean;
};

export type Member = {
  id: string;
  email: string;
  full_name: string | null;
  is_active: boolean;
  membership: Membership;
};

export type Invitation = {
  id: string;
  organization_id: string;
  email: string;
  role: Role;
  status: string;
  expires_at: string;
  created_at: string;
  /** Only while e-mails are not delivered (development): shown once. */
  token?: string | null;
};

export type AnswerSource = {
  number: number;
  cited: boolean;
  chunk_id: string;
  document_id: string;
  version_id: string;
  title: string;
  heading: string | null;
  snippet: string;
  start_char: number;
  end_char: number;
};

export type Answer = {
  question: string;
  answer: string;
  abstained: boolean;
  verified: boolean;
  sources: AnswerSource[];
  prompt_id: string;
  model: string | null;
  note: string | null;
  timings_ms: Record<string, number>;
  /** pt, en or fr: the language the answer is written in. */
  language?: string;
  /** Present when the answer comes from a database (AL-4), cited [D1]. */
  data?: AnswerData | null;
  /** An action offered under a checked answer (ADR-009): it runs only if the person confirms. */
  action?: ActionProposal | null;
  /** E-mailing the checked answer, first to the person themselves (Phases 2c, 2d). */
  email_action?: ActionProposal | null;
  /** The anonymous answer the person can rate (AL50); absent if it was not counted. */
  answer_id?: string | null;
};

export type ActionProposal = {
  id: string;
  kind: "save_report" | "email_me" | "send_email";
  /** What will happen, in the language of the answer. */
  preview: string;
  expires_at: string;
  /** For an e-mail: the editable draft, first to the person's own address. */
  draft?: EmailDraft | null;
};

export type EmailDraft = {
  recipient: string;
  recipients?: string[];
  subject: string;
  body: string;
  /** The platform may send it; otherwise only the person's own e-mail program. */
  can_send?: boolean;
  /** Other recipients and a rewrite by the agent (Phase 2d). */
  can_compose?: boolean;
};

export type EmailRecipient = {
  address: string;
  name?: string | null;
  kind: "self" | "member" | "external";
  /** Sources of the e-mail this colleague may not open. */
  missing_sources: number;
  data_allowed: boolean;
  /** Why the platform would not send to it; null: it may. */
  blocked: "no_access" | "domain_not_allowed" | "viewer" | null;
};

/** A draft and what the platform found before it is sent (Phase 2d). */
export type EmailReview = {
  recipients: EmailRecipient[];
  subject: string;
  body: string;
  /** Numbers found nowhere in the answer, its sources, rows or the objective. */
  unsupported_numbers: string[];
  needs_external_ok: boolean;
  can_send: boolean;
  prompt_id?: string | null;
};

export type ActionStatus = "proposed" | "confirmed" | "done" | "failed" | "cancelled" | "expired";

export type AnswerData = {
  connection_id: string;
  connection_name: string;
  /** The read-only query that ran. */
  sql: string;
  columns: string[];
  rows: (string | number | boolean | null)[][];
  truncated: boolean;
};

export type AnswerErrorKind =
  | "unavailable"
  | "forbidden"
  | "invalid"
  | "signedOut"
  | "network"
  | "tooMany"
  | "unknown";

export function errorKindFromStatus(status: number): AnswerErrorKind {
  if (status === 401) return "signedOut";
  if (status === 403 || status === 404) return "forbidden";
  if (status === 400 || status === 422) return "invalid";
  if (status === 503) return "unavailable";
  // The person's own limit of questions per hour or per day.
  if (status === 429) return "tooMany";
  return "unknown";
}

export type Connection = {
  id: string;
  provider: string;
  name: string;
  status: string;
  last_synced_at: string | null;
  last_error: string | null;
  disconnected_at: string | null;
  /** Not secret: for a database, where it is (never the login). */
  settings?: Record<string, unknown>;
};

export type Upload = {
  id: string;
  connection_id: string;
  filename: string;
  mime_type: string;
  size_bytes: number;
  visibility?: "organization" | "private" | "people";
  created_at: string;
};

export type DocumentItem = {
  id: string;
  connection_id: string;
  title: string;
  mime_type: string | null;
  status: "pending" | "active" | "failed" | "removed" | string;
  last_synced_at: string | null;
  updated_at: string;
  /** Where it comes from and the kind of sharing, never who (AL-9). */
  source?: { provider: string; name: string } | null;
  audience?: Audience | null;
};

export const AUDIENCES = ["organization", "only_you", "people", "source"] as const;
export type Audience = (typeof AUDIENCES)[number];

export type DashboardData = {
  days: { date: string; questions: number; unanswered: number }[];
  questions: number;
  /** Answered with "no safe answer": where the documents fall short. */
  unanswered: number;
  languages: Record<string, number>;
  /** Only documents the viewer can open. */
  top_documents: { document_id: string; title: string; citations: number }[];
  documents: Record<string, number>;
  members: number;
  /** Useful or not, last 30 days (AL50). Never who. */
  feedback?: FeedbackTotals;
};

export type FeedbackReason = "wrong" | "incomplete" | "sources" | "language" | "other";

export type FeedbackTotals = { up: number; down: number; reasons: Partial<Record<FeedbackReason, number>> };

/** A comment, or a question and answer shared on purpose. Never the person's name. */
export type FeedbackComment = {
  rating: "up" | "down";
  reason: FeedbackReason | null;
  comment: string | null;
  question: string | null;
  answer: string | null;
  given_on: string;
};

export type FeedbackReport = FeedbackTotals & { days: number; comments: FeedbackComment[] };

export type GapReason = "no_sources" | "not_found" | "checks" | "not_relevant";

/** Why and where questions found no safe answer (AL-3). No people, no text. */
export type GapsData = {
  days: number;
  unanswered: number;
  reasons: Record<GapReason, number>;
  /** Only documents the viewer can open, read by at least min_questions. */
  documents: { document_id: string; title: string; questions: number }[];
  hidden_documents: number;
  min_questions: number;
};

/** What the worker read from a connected database: names, never rows. */
export type DatabaseColumn = { name: string; type: string; nullable: boolean; comment: string | null };

export type DatabaseTable = {
  schema: string;
  name: string;
  kind: "table" | "view";
  rows_estimate: number | null;
  comment: string | null;
  columns: DatabaseColumn[];
};

export type DatabaseCatalog = { schemas: string[]; tables: DatabaseTable[]; truncated: boolean };

export type DatabaseSource = Connection & {
  catalog: DatabaseCatalog | null;
  catalogUpdatedAt: string | null;
};

export const SSL_MODES = ["require", "verify-ca", "verify-full", "disable"] as const;
export type SslMode = (typeof SSL_MODES)[number];

/** A colleague as other members see them: name and role, no e-mail. */
export type Colleague = { user_id: string; full_name: string; role: "owner" | "admin" | "member" | "viewer" };

/** One document for its own page (AL-10): never one the caller cannot open. */
export type DocumentPage = {
  document: DocumentItem;
  read_at: string | null;
  passages: number;
  /** focus: the passage asked for with ?passage= (AL52). */
  excerpt: { heading: string | null; content: string; focus?: boolean }[];
  failure: string | null;
};

export type TaskFrequency = "daily" | "weekly";

/** A question asked again on a schedule (ADR-009, Phase 2b); only its owner sees it. */
export type Task = {
  id: string;
  question: string;
  language: string;
  frequency: TaskFrequency;
  /** 0 is Monday; only for weekly tasks. */
  weekday: number | null;
  hour: number;
  time_zone: string;
  enabled: boolean;
  /** "membership" when the platform stopped it. */
  stopped_reason: string | null;
  next_run_at: string;
  last_run: { status: TaskRunStatus; created_at: string } | null;
};

export type TaskRunStatus = "answered" | "no_answer" | "failed";

export type TaskRun = {
  id: string;
  status: TaskRunStatus;
  answer: string;
  verified: boolean;
  language: string;
  sources: { number: number; title: string; heading: string | null; snippet: string }[];
  data: { connection_name: string; columns: string[]; rows: unknown[][] } | null;
  error: string | null;
  created_at: string;
};

/** What happened and where; never the answer. */
export type Alert = {
  id: string;
  kind: "task_done" | "task_failed";
  task_id: string | null;
  run_id: string | null;
  question: string | null;
  read: boolean;
  created_at: string;
};
