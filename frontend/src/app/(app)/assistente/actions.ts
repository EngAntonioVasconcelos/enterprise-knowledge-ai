"use server";

import { redirect } from "next/navigation";

import type { ActionStatus, Colleague, EmailReview, FeedbackReason, Organization } from "@/lib/api-types";
import { backendFetch, SignedOutError } from "@/lib/backend";
import { slugify } from "@/lib/slug";

export type CreateOrganizationState = {
  error?: "invalid" | "signedOut" | "unavailable";
  name?: string;
};

const ATTEMPTS = 3;

/**
 * Creates an organization with the signed-in person as its owner, then
 * opens the assistant in it. The technical name comes from the name; if it
 * is taken, a short random ending is added (the name itself may repeat).
 */
export async function createOrganization(
  _previous: CreateOrganizationState,
  form: FormData,
): Promise<CreateOrganizationState> {
  const name = String(form.get("name") ?? "").trim().replace(/\s+/g, " ");
  if (name.length < 2 || name.length > 150) return { error: "invalid", name };

  const base = slugify(name);
  let created: Organization | null = null;
  try {
    for (let attempt = 0; attempt < ATTEMPTS && !created; attempt += 1) {
      const slug = attempt === 0 ? base : `${base}-${crypto.randomUUID().slice(0, 6)}`;
      const response = await backendFetch("/organizations/", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ name, slug }),
      });
      if (response.status === 409) continue;
      if (response.status === 401) return { error: "signedOut", name };
      if (response.status === 400 || response.status === 422) return { error: "invalid", name };
      if (!response.ok) return { error: "unavailable", name };
      created = (await response.json()) as Organization;
    }
  } catch (error) {
    return { error: error instanceof SignedOutError ? "signedOut" : "unavailable", name };
  }
  if (!created) return { error: "unavailable", name };
  redirect(`/assistente?org=${created.id}`);
}

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

export type ActionOutcome =
  | { status: ActionStatus; error?: string | null }
  | { failure: "tooMany" | "unavailable" };

/**
 * Confirms or cancels an action the agent offered under an answer (ADR-009).
 * The backend runs it once, only for the person it was offered to.
 */
export async function decideAction(
  organizationId: string,
  actionId: string,
  decision: "confirm" | "cancel",
  /** For an e-mail: the person's edits of the draft. Never a recipient. */
  edits?: { subject: string; body: string },
): Promise<ActionOutcome> {
  if (!UUID.test(organizationId) || !UUID.test(actionId) || !["confirm", "cancel"].includes(decision)) {
    return { failure: "unavailable" };
  }
  try {
    const sendEdits =
      decision === "confirm" &&
      edits !== undefined &&
      typeof edits.subject === "string" &&
      typeof edits.body === "string";
    const response = await backendFetch(`/organizations/${organizationId}/actions/${actionId}/${decision}`, {
      method: "POST",
      ...(sendEdits
        ? {
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ subject: edits.subject.slice(0, 200), body: edits.body.slice(0, 20000) }),
          }
        : {}),
    });
    if (response.status === 429) return { failure: "tooMany" };
    if (!response.ok) return { failure: "unavailable" };
    const body = (await response.json()) as { status: ActionStatus; error?: string | null };
    return { status: body.status, error: body.error ?? null };
  } catch (error) {
    if (error instanceof SignedOutError) return { failure: "unavailable" };
    return { failure: "unavailable" };
  }
}

export type EmailRequest = {
  /** Addresses the person typed or ids of members they chose. */
  recipients: string[];
  objective?: string;
  tone?: "formal" | "neutral" | "friendly";
};

export type ReviewOutcome =
  | { review: EmailReview }
  | { failure: "tooMany" | "unavailable" | "invalid" | "expired" };

export type EmailOutcome =
  | { status: ActionStatus; error?: string | null }
  | { failure: "tooMany" | "unavailable" | "refused" };

const TONES = ["formal", "neutral", "friendly"];

function recipientsOf(values: unknown): string[] | null {
  if (!Array.isArray(values) || values.length < 1 || values.length > 3) return null;
  const clean = values.filter((v): v is string => typeof v === "string").map((v) => v.trim().slice(0, 254));
  return clean.length === values.length && clean.every(Boolean) ? clean : null;
}

async function review(path: string, payload: Record<string, unknown>): Promise<ReviewOutcome> {
  try {
    const response = await backendFetch(path, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    if (response.status === 429) return { failure: "tooMany" };
    if (response.status === 400 || response.status === 422) {
      const detail = String(((await response.json().catch(() => ({}))) as { detail?: unknown }).detail ?? "");
      return { failure: detail.includes("no longer") ? "expired" : "invalid" };
    }
    if (!response.ok) return { failure: "unavailable" };
    return { review: (await response.json()) as EmailReview };
  } catch {
    return { failure: "unavailable" };
  }
}

/**
 * The agent writes the e-mail for the person's purpose (ADR-009, Phase 2d).
 * Nothing is sent: the person reads the draft and the checks first.
 */
export async function composeEmail(
  organizationId: string,
  actionId: string,
  request: EmailRequest,
): Promise<ReviewOutcome> {
  const recipients = recipientsOf(request.recipients);
  if (!UUID.test(organizationId) || !UUID.test(actionId) || !recipients) return { failure: "invalid" };
  const tone = TONES.includes(request.tone ?? "") ? request.tone : "neutral";
  return review(`/organizations/${organizationId}/actions/${actionId}/compose`, {
    recipients,
    objective: String(request.objective ?? "").slice(0, 500),
    tone,
  });
}

/** The same checks on a draft the person edited, without the model. */
export async function checkEmail(
  organizationId: string,
  actionId: string,
  request: EmailRequest & { subject: string; body: string },
): Promise<ReviewOutcome> {
  const recipients = recipientsOf(request.recipients);
  if (!UUID.test(organizationId) || !UUID.test(actionId) || !recipients) return { failure: "invalid" };
  return review(`/organizations/${organizationId}/actions/${actionId}/check`, {
    recipients,
    subject: String(request.subject ?? "").slice(0, 200),
    body: String(request.body ?? "").slice(0, 20000),
    objective: String(request.objective ?? "").slice(0, 500),
  });
}

/**
 * Sends the e-mail, or records that it opens in the person's own e-mail
 * program ("mailto"), or cancels it. The backend checks every recipient
 * again; a refusal comes back as "refused".
 */
export async function sendEmail(
  organizationId: string,
  actionId: string,
  decision: "confirm" | "cancel",
  email?: {
    subject: string;
    body: string;
    recipients: string[];
    via: "eka" | "mailto";
    externalOk: boolean;
  },
): Promise<EmailOutcome> {
  if (!UUID.test(organizationId) || !UUID.test(actionId) || !["confirm", "cancel"].includes(decision)) {
    return { failure: "unavailable" };
  }
  let payload: Record<string, unknown> | null = null;
  if (decision === "confirm") {
    const recipients = recipientsOf(email?.recipients);
    if (!email || !recipients || !["eka", "mailto"].includes(email.via)) return { failure: "refused" };
    payload = {
      subject: String(email.subject).slice(0, 200),
      body: String(email.body).slice(0, 20000),
      recipients,
      via: email.via,
      external_ok: email.externalOk === true,
    };
  }
  try {
    const response = await backendFetch(`/organizations/${organizationId}/actions/${actionId}/${decision}`, {
      method: "POST",
      ...(payload ? { headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload) } : {}),
    });
    if (response.status === 429) return { failure: "tooMany" };
    if (response.status === 400 || response.status === 422) return { failure: "refused" };
    if (!response.ok) return { failure: "unavailable" };
    const body = (await response.json()) as { status: ActionStatus; error?: string | null };
    return { status: body.status, error: body.error ?? null };
  } catch {
    return { failure: "unavailable" };
  }
}

/** Colleagues to choose as recipients; empty for viewers. */
export async function listColleagues(organizationId: string): Promise<Colleague[]> {
  if (!UUID.test(organizationId)) return [];
  try {
    const response = await backendFetch(`/organizations/${organizationId}/directory/?limit=100`);
    return response.ok ? ((await response.json()) as Colleague[]) : [];
  } catch {
    return [];
  }
}


export type FeedbackBody = {
  rating: "up" | "down";
  reason?: FeedbackReason | null;
  comment?: string | null;
  /** Off by default: only then do the question and the answer reach the admins, never the name. */
  share?: boolean;
  question?: string;
  answer?: string;
};

export type FeedbackOutcome = { ok: true } | { failure: "tooOld" | "unavailable" };

const REASONS: FeedbackReason[] = ["wrong", "incomplete", "sources", "language", "other"];

/** The person's own opinion of one answer (AL50). One per answer; a later one replaces it. */
export async function giveFeedback(
  organizationId: string,
  answerId: string,
  body: FeedbackBody,
): Promise<FeedbackOutcome> {
  if (!UUID.test(organizationId) || !UUID.test(answerId) || !["up", "down"].includes(body.rating)) {
    return { failure: "unavailable" };
  }
  const down = body.rating === "down";
  const share = down && body.share === true && typeof body.question === "string" && typeof body.answer === "string";
  const payload = {
    rating: body.rating,
    reason: down && body.reason && REASONS.includes(body.reason) ? body.reason : null,
    comment: down && body.comment?.trim() ? body.comment.trim().slice(0, 500) : null,
    share,
    ...(share ? { question: body.question!.slice(0, 500), answer: body.answer!.slice(0, 4000) } : {}),
  };
  try {
    const response = await backendFetch(`/organizations/${organizationId}/answers/${answerId}/feedback`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    if (response.status === 404) return { failure: "tooOld" };
    return response.ok ? { ok: true } : { failure: "unavailable" };
  } catch {
    return { failure: "unavailable" };
  }
}

/**
 * Up to three questions to ask next, from the question, the checked
 * answer and the passages the person already has on screen (AL52). Empty when there are none or the
 * model is unavailable: the suggestions are a help, never a blocker.
 */
export async function suggestFollowUps(
  organizationId: string,
  question: string,
  answer: string,
  language?: string,
  /** The passages shown beside the answer: the model may ask only what they say. */
  sources: string[] = [],
): Promise<string[]> {
  if (!UUID.test(organizationId) || typeof question !== "string" || typeof answer !== "string") return [];
  if (!question.trim() || !answer.trim()) return [];
  try {
    const response = await backendFetch(`/organizations/${organizationId}/answers/follow-ups`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        question: question.slice(0, 500),
        answer: answer.slice(0, 4000),
        ...(language && ["pt", "en", "fr"].includes(language) ? { language } : {}),
        sources: (Array.isArray(sources) ? sources : [])
          .filter((source): source is string => typeof source === "string" && source.trim().length > 0)
          .slice(0, 8)
          .map((source) => source.slice(0, 1000)),
      }),
    });
    if (!response.ok) return [];
    const body = (await response.json()) as { questions?: unknown };
    return Array.isArray(body.questions)
      ? body.questions.filter((q): q is string => typeof q === "string" && q.length <= 120).slice(0, 3)
      : [];
  } catch {
    return [];
  }
}
