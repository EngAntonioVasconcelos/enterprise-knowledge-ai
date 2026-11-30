"use client";

import { Check, Copy, ThumbsDown, ThumbsUp } from "lucide-react";
import { useState, useTransition } from "react";

import { useI18n } from "@/i18n/client";
import type { Answer, FeedbackReason } from "@/lib/api-types";

export type GiveFeedback = (
  organizationId: string,
  answerId: string,
  body: {
    rating: "up" | "down";
    reason?: FeedbackReason | null;
    comment?: string | null;
    share?: boolean;
    question?: string;
    answer?: string;
  },
) => Promise<{ ok: true } | { failure: "tooOld" | "unavailable" }>;

const REASONS: FeedbackReason[] = ["wrong", "incomplete", "sources", "language", "other"];

const button =
  "inline-flex h-8 items-center gap-1.5 rounded-control border px-2.5 text-meta font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-signal";
const idle = "border-line bg-surface text-ink-soft hover:border-signal hover:text-signal-deep";
const chosen = "border-signal bg-signal-wash text-signal-deep";

/**
 * Useful or not, under an answer (AL50). One click for "useful"; "not useful"
 * asks why. The question and the answer reach the admins only if the person
 * ticks the box, and never with their name.
 */
export function FeedbackBar({
  organizationId,
  answer,
  give,
}: {
  organizationId: string;
  answer: Answer;
  give?: GiveFeedback;
}) {
  const t = useI18n().t.assistant.feedback;
  const [rating, setRating] = useState<"up" | "down" | null>(null);
  const [step, setStep] = useState<"choose" | "why" | "done">("choose");
  const [reason, setReason] = useState<FeedbackReason | null>(null);
  const [comment, setComment] = useState("");
  const [share, setShare] = useState(false);
  const [error, setError] = useState<"tooOld" | "unavailable" | null>(null);
  const [copied, setCopied] = useState(false);
  const [pending, startTransition] = useTransition();
  const answerId = answer.answer_id;
  const canRate = Boolean(give && answerId);

  const send = (body: Parameters<GiveFeedback>[2]) => {
    if (!give || !answerId) return;
    setError(null);
    startTransition(async () => {
      const outcome = await give(organizationId, answerId, body);
      if ("ok" in outcome) setStep("done");
      else setError(outcome.failure);
    });
  };

  const up = () => {
    setRating("up");
    send({ rating: "up" });
  };

  const down = () => {
    setRating("down");
    setStep("why");
    setError(null);
  };

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(answer.answer);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    } catch {
      setCopied(false);
    }
  };

  return (
    // "contents": its buttons sit in the answer's action bar, its form below it.
    <div className="contents">
      <>
        {canRate && step !== "done" ? (
          <>
            <span className="mr-1 text-meta text-ink-faint">{t.label}</span>
            <button
              type="button"
              aria-pressed={rating === "up"}
              disabled={pending}
              onClick={up}
              className={`${button} ${rating === "up" ? chosen : idle}`}
            >
              <ThumbsUp aria-hidden className="size-3.5" strokeWidth={2} />
              {t.up}
            </button>
            <button
              type="button"
              aria-pressed={rating === "down"}
              aria-expanded={step === "why"}
              disabled={pending}
              onClick={down}
              className={`${button} ${rating === "down" ? chosen : idle}`}
            >
              <ThumbsDown aria-hidden className="size-3.5" strokeWidth={2} />
              {t.down}
            </button>
          </>
        ) : null}
        {step === "done" ? (
          <p role="status" className="flex items-center gap-1.5 text-meta text-ink-soft">
            <Check aria-hidden className="size-3.5 text-signal" strokeWidth={2.5} />
            {t.thanks}
          </p>
        ) : null}
        <button type="button" onClick={copy} className={`${button} ${idle}`}>
          {copied ? <Check aria-hidden className="size-3.5" strokeWidth={2.5} /> : <Copy aria-hidden className="size-3.5" strokeWidth={2} />}
          {copied ? t.copied : t.copy}
        </button>
      </>

      {step === "why" ? (
        <form
          aria-label={t.whatWrong}
          className="order-last basis-full rounded-control border border-line bg-surface px-5 py-4"
          onSubmit={(event) => {
            event.preventDefault();
            send({
              rating: "down",
              reason,
              comment: comment.trim() || null,
              share,
              ...(share ? { question: answer.question, answer: answer.answer } : {}),
            });
          }}
        >
          <fieldset>
            <legend className="text-meta font-medium text-ink">{t.whatWrong}</legend>
            <div className="mt-2 flex flex-wrap gap-2">
              {REASONS.map((value) => (
                <button
                  key={value}
                  type="button"
                  aria-pressed={reason === value}
                  onClick={() => setReason(reason === value ? null : value)}
                  className={`${button} ${reason === value ? chosen : idle}`}
                >
                  {t.reasons[value]}
                </button>
              ))}
            </div>
          </fieldset>

          <label className="mt-4 block text-meta font-medium text-ink" htmlFor="feedback-comment">
            {t.comment}
          </label>
          <textarea
            id="feedback-comment"
            value={comment}
            maxLength={500}
            rows={2}
            placeholder={t.commentPlaceholder}
            onChange={(event) => setComment(event.target.value)}
            className="mt-1.5 w-full resize-y rounded-control border border-line-strong bg-surface px-3 py-2 text-body text-ink outline-none focus-visible:ring-2 focus-visible:ring-signal"
          />

          <label className="mt-3 flex items-start gap-2.5 text-body text-ink">
            <input
              type="checkbox"
              checked={share}
              onChange={(event) => setShare(event.target.checked)}
              className="mt-1 size-4 accent-[var(--color-signal)]"
            />
            <span>
              {t.share}
              <span className="block text-meta text-ink-faint">{t.shareHint}</span>
            </span>
          </label>

          <div className="mt-4 flex items-center gap-2">
            <button
              type="submit"
              disabled={pending}
              className="h-9 rounded-control bg-ink px-4 text-body font-medium text-white transition-colors hover:bg-signal-deep disabled:cursor-not-allowed disabled:bg-line-strong"
            >
              {pending ? t.sending : t.send}
            </button>
            <button
              type="button"
              onClick={() => {
                setStep("choose");
                setRating(null);
              }}
              className="h-9 rounded-control px-3 text-body font-medium text-ink-soft hover:text-ink"
            >
              {t.cancel}
            </button>
          </div>
        </form>
      ) : null}

      {error ? (
        <p role="alert" className="order-last basis-full text-meta text-caution">
          {error === "tooOld" ? t.tooOld : t.failed}
        </p>
      ) : null}
    </div>
  );
}
