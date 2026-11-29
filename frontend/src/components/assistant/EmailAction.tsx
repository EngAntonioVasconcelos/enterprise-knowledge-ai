"use client";

import { Mail } from "lucide-react";
import { useState, useTransition } from "react";

import type { ActionOutcome } from "@/app/(app)/assistente/actions";
import { useI18n } from "@/i18n/client";
import type { ActionProposal } from "@/lib/api-types";

export type SendEmail = (
  organizationId: string,
  actionId: string,
  decision: "confirm" | "cancel",
  edits?: { subject: string; body: string },
) => Promise<ActionOutcome>;

type Shown = "closed" | "editing" | "done" | "cancelled" | "expired" | "failed" | "tooMany" | "unavailable" | "invalid";

const field =
  "w-full rounded-control border border-line-strong bg-surface px-3 py-2 text-body text-ink outline-none focus-visible:ring-2 focus-visible:ring-signal";

/**
 * E-mails a checked answer to the person themselves (ADR-009, Phase 2c).
 * The draft is theirs to edit; the address is their own and cannot be
 * changed; nothing leaves until they press Send.
 */
export function EmailAction({
  organizationId,
  action,
  send,
}: {
  organizationId: string;
  action: ActionProposal;
  send: SendEmail;
}) {
  const t = useI18n().t.assistant.email;
  const draft = action.draft;
  const [shown, setShown] = useState<Shown>("closed");
  const [subject, setSubject] = useState(draft?.subject ?? "");
  const [body, setBody] = useState(draft?.body ?? "");
  const [pending, startTransition] = useTransition();
  if (!draft) return null;

  const decide = (decision: "confirm" | "cancel") =>
    startTransition(async () => {
      if (decision === "confirm" && (!subject.trim() || !body.trim())) {
        setShown("invalid");
        return;
      }
      const outcome = await send(organizationId, action.id, decision, decision === "confirm" ? { subject, body } : undefined);
      if ("failure" in outcome) setShown(outcome.failure);
      else setShown(outcome.status === "done" ? "done" : outcome.status === "cancelled" ? "cancelled" : outcome.status === "expired" ? "expired" : "failed");
    });

  if (shown === "closed") {
    return (
      <button
        type="button"
        onClick={() => setShown("editing")}
        className="mt-4 ml-3 inline-flex h-9 items-center gap-2 rounded-control border border-line bg-surface px-3.5 text-body font-medium text-ink transition-colors hover:border-signal hover:text-signal-deep"
      >
        <Mail aria-hidden className="size-4 text-signal" />
        {t.open}
      </button>
    );
  }
  if (shown === "done" || shown === "cancelled") {
    return (
      <p role="status" className="mt-4 flex items-center gap-2 text-body text-ink-soft">
        <Mail aria-hidden className="size-4 text-signal" />
        {shown === "done" ? t.done(draft.recipient) : t.cancelled}
      </p>
    );
  }

  return (
    <section aria-label={t.title} className="mt-4 rounded-control border border-line bg-surface px-5 py-4">
      <h3 className="flex items-center gap-2 text-body font-semibold">
        <Mail aria-hidden className="size-5 text-signal" />
        {t.title}
      </h3>
      <p className="mt-3 text-meta text-ink-soft">
        {t.to}: <span className="font-medium text-ink">{draft.recipient}</span>
      </p>
      <label className="mt-3 grid gap-1.5 text-meta text-ink-soft">
        {t.subject}
        <input value={subject} maxLength={200} onChange={(event) => setSubject(event.target.value)} className={field} />
      </label>
      <label className="mt-3 grid gap-1.5 text-meta text-ink-soft">
        {t.body}
        <textarea
          value={body}
          maxLength={20000}
          rows={8}
          onChange={(event) => setBody(event.target.value)}
          className={`${field} font-reading leading-relaxed`}
        />
      </label>
      <div className="mt-4 flex flex-wrap items-center gap-3">
        <button
          type="button"
          onClick={() => decide("confirm")}
          disabled={pending}
          className="h-9 rounded-control bg-ink px-4 text-body font-medium text-white transition-colors hover:bg-signal-deep disabled:cursor-not-allowed disabled:bg-line-strong"
        >
          {pending ? t.working : t.send}
        </button>
        <button
          type="button"
          onClick={() => decide("cancel")}
          disabled={pending}
          className="h-9 rounded-control px-3 text-body font-medium text-ink-soft hover:text-ink"
        >
          {t.cancel}
        </button>
      </div>
      {shown === "editing" ? (
        <p className="mt-3 text-meta text-ink-faint">{t.note}</p>
      ) : (
        <p role="status" className="mt-3 text-body text-caution">
          {t[shown]}
        </p>
      )}
    </section>
  );
}
