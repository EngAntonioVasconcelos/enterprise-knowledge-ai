"use client";

import { FileText } from "lucide-react";
import Link from "next/link";
import { useState, useTransition } from "react";

import type { ActionOutcome } from "@/app/(app)/assistente/actions";
import { useI18n } from "@/i18n/client";
import type { ActionProposal } from "@/lib/api-types";

type Shown = "offered" | "done" | "cancelled" | "expired" | "failed" | "tooMany" | "unavailable";

function shownFor(outcome: ActionOutcome): Shown {
  if ("failure" in outcome) return outcome.failure;
  if (outcome.status === "done") return "done";
  if (outcome.status === "cancelled") return "cancelled";
  if (outcome.status === "expired") return "expired";
  return "failed";
}

/**
 * The offer under a checked answer to keep it as a private report (ADR-009).
 * Nothing is saved until the person presses Save; the backend saves it once.
 */
export type DecideAction = (
  organizationId: string,
  actionId: string,
  decision: "confirm" | "cancel",
  edits?: { subject: string; body: string },
) => Promise<ActionOutcome>;

// The server action comes from the page (a Server Component), so this
// client component never imports server code.
export function ReportAction({
  organizationId,
  action,
  decide: decideAction,
  compact = false,
}: {
  organizationId: string;
  action: ActionProposal;
  decide: DecideAction;
  /** In the answer's action bar: a button first, the offer only when pressed (AL51). */
  compact?: boolean;
}) {
  const t = useI18n().t.assistant.report;
  const [shown, setShown] = useState<Shown>("offered");
  const [open, setOpen] = useState(!compact);
  const [pending, startTransition] = useTransition();

  const decide = (decision: "confirm" | "cancel") =>
    startTransition(async () => setShown(shownFor(await decideAction(organizationId, action.id, decision))));

  if (!open && shown === "offered") {
    return (
      <button
        type="button"
        onClick={() => setOpen(true)}
        className="inline-flex h-9 items-center gap-2 rounded-control border border-line bg-surface px-3.5 text-body font-medium text-ink transition-colors hover:border-signal hover:text-signal-deep"
      >
        <FileText aria-hidden className="size-4 text-signal" />
        {t.offer}
      </button>
    );
  }

  if (shown === "cancelled") {
    return (
      <p role="status" className="mt-8 text-meta text-ink-faint">
        {t.cancelled}
      </p>
    );
  }

  return (
    <section aria-label={t.title} className="mt-8 rounded-control border border-line bg-surface px-5 py-4">
      <div className="flex items-start gap-3">
        <FileText aria-hidden className="mt-0.5 size-5 shrink-0 text-signal" />
        <div className="min-w-0 flex-1">
          <h3 className="text-body font-semibold">{t.title}</h3>
          {shown === "done" ? (
            <p role="status" className="mt-1 text-body text-ink-soft">
              {t.done}{" "}
              <Link href="/documentos" className="font-medium text-signal-deep underline underline-offset-2">
                {t.open}
              </Link>
            </p>
          ) : (
            <>
              <p className="mt-1 text-body text-ink-soft text-pretty">{action.preview}</p>
              {shown === "offered" ? (
                <>
                  <div className="mt-4 flex flex-wrap items-center gap-3">
                    <button
                      type="button"
                      onClick={() => decide("confirm")}
                      disabled={pending}
                      className="h-9 rounded-control bg-ink px-4 text-body font-medium text-white transition-colors hover:bg-signal-deep disabled:cursor-not-allowed disabled:bg-line-strong"
                    >
                      {pending ? t.working : t.confirm}
                    </button>
                    <button
                      type="button"
                      onClick={() => decide("cancel")}
                      disabled={pending}
                      className="h-9 rounded-control px-3 text-body font-medium text-ink-soft hover:text-ink disabled:cursor-not-allowed"
                    >
                      {t.cancel}
                    </button>
                  </div>
                  <p className="mt-3 text-meta text-ink-faint">{t.note}</p>
                </>
              ) : (
                <p role="status" className="mt-3 text-body text-caution">
                  {t[shown]}
                </p>
              )}
            </>
          )}
        </div>
      </div>
    </section>
  );
}
