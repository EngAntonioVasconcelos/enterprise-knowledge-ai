"use client";

import { CornerDownRight } from "lucide-react";
import { useEffect, useState } from "react";

import { useI18n } from "@/i18n/client";
import type { Answer } from "@/lib/api-types";

/** The passages of the documents the answer cites, as shown beside it:
 * passages of other documents lead the suggestions off the subject. */
export function onSubject(answer: Answer): string[] {
  const cited = new Set(answer.sources.filter((source) => source.cited).map((source) => source.document_id));
  return answer.sources.filter((source) => cited.has(source.document_id)).map((source) => source.snippet);
}

export type SuggestFollowUps = (
  organizationId: string,
  question: string,
  answer: string,
  language?: string,
  sources?: string[],
) => Promise<string[]>;

/**
 * "Continue with": up to three next questions under a checked answer
 * (AL52). Asked for after the answer is shown, so it never slows it down;
 * nothing is shown when there are none.
 */
export function FollowUps({
  organizationId,
  answer,
  suggest,
  onAsk,
}: {
  organizationId: string;
  answer: Answer;
  suggest: SuggestFollowUps;
  onAsk: (question: string) => void;
}) {
  const t = useI18n().t.assistant.followUps;
  const [questions, setQuestions] = useState<string[] | null>(null);

  useEffect(() => {
    let live = true;
    suggest(
      organizationId,
      answer.question,
      answer.answer,
      answer.language,
      onSubject(answer),
    )
      .then((found) => live && setQuestions(found))
      .catch(() => live && setQuestions([]));
    return () => {
      live = false;
    };
  }, [organizationId, answer, suggest]);

  if (questions !== null && !questions.length) return null;

  return (
    <section aria-label={t.title} aria-busy={questions === null} className="mt-8 max-w-[40rem]">
      <h3 className="text-meta font-medium text-ink-faint">{t.title}</h3>
      <ul className="mt-2 border-t border-line">
        {questions === null
          ? [0, 1, 2].map((index) => (
              <li key={index} aria-hidden className="border-b border-line py-3">
                <span className="eka-pulse block h-3 rounded-full bg-line" style={{ width: `${70 - index * 12}%` }} />
              </li>
            ))
          : questions.map((question) => (
              <li key={question} className="border-b border-line">
                <button
                  type="button"
                  onClick={() => onAsk(question)}
                  className="group flex w-full items-center gap-3 py-2.5 text-left text-body text-ink-soft transition-colors hover:text-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-signal"
                >
                  <CornerDownRight aria-hidden className="size-4 shrink-0 text-ink-faint group-hover:text-signal" strokeWidth={1.75} />
                  <span className="min-w-0 flex-1">{question}</span>
                </button>
              </li>
            ))}
      </ul>
    </section>
  );
}
