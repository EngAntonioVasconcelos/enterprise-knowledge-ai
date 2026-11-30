import { ArrowUpRight, ShieldCheck } from "lucide-react";
import Link from "next/link";

import type { Messages } from "@/i18n/pt-PT";
import { askHref, GUIDE_GROUPS, GUIDE_QUESTIONS } from "@/lib/guide";

/** How to test EKA (C4), with the test conditions (C5). Open to everyone:
 *  the invitation links to it before signing in. */
export function GuideText({ t, privacyTitle }: { t: Messages["guide"]; privacyTitle: string }) {
  return (
    <article className="max-w-[68ch]">
      <h1 className="text-[2rem] leading-[1.15] font-semibold tracking-[-0.02em] text-balance">{t.title}</h1>
      <p className="mt-6 font-reading text-answer text-ink text-pretty">{t.lead}</p>

      <section aria-labelledby="guide-steps" className="mt-10">
        <h2 id="guide-steps" className="text-lead font-semibold tracking-[-0.01em]">{t.stepsTitle}</h2>
        <ol className="mt-4 grid gap-3">
          {t.steps.map((step, index) => (
            <li key={step} className="grid grid-cols-[1.75rem_minmax(0,1fr)] gap-3">
              <span aria-hidden className="mt-0.5 flex size-6 items-center justify-center rounded-full bg-signal-wash text-meta font-semibold text-signal-deep tabular-nums">
                {index + 1}
              </span>
              <span className="font-reading text-body text-ink text-pretty">{step}</span>
            </li>
          ))}
        </ol>
      </section>

      <section aria-labelledby="guide-questions" className="mt-12">
        <h2 id="guide-questions" className="text-lead font-semibold tracking-[-0.01em]">{t.questionsTitle}</h2>
        <p className="mt-1 text-meta text-ink-soft">{t.questionsHint}</p>
        {GUIDE_GROUPS.map((group) => (
          <div key={group} className="mt-6">
            <h3 className="text-meta font-medium text-ink-faint">{t.groups[group]}</h3>
            <ul className="mt-2 border-t border-line">
              {GUIDE_QUESTIONS.filter((item) => item.group === group).map((item) => (
                <li key={item.question} className="border-b border-line">
                  <a
                    href={askHref(item.question)}
                    className="group flex items-center gap-3 py-2.5 text-body text-ink transition-colors hover:text-signal-deep"
                  >
                    <span className="min-w-0 flex-1">{item.question}</span>
                    <ArrowUpRight aria-hidden className="size-4 shrink-0 text-ink-faint group-hover:text-signal" />
                  </a>
                </li>
              ))}
            </ul>
            {group === "permissions" ? (
              <p className="mt-2 border-l-2 border-caution pl-4 text-meta text-ink-soft text-pretty">{t.permissionsNote}</p>
            ) : null}
          </div>
        ))}
      </section>

      <section aria-labelledby="guide-expect" className="mt-12">
        <h2 id="guide-expect" className="text-lead font-semibold tracking-[-0.01em]">{t.expectTitle}</h2>
        <ul className="mt-3 grid gap-2.5">
          {t.expect.map((item) => (
            <li key={item} className="border-l-2 border-line pl-4 font-reading text-body text-ink text-pretty">{item}</li>
          ))}
        </ul>
      </section>

      <section id="condicoes" aria-labelledby="guide-conditions" className="mt-12 scroll-mt-8 rounded-control border border-line bg-surface px-5 py-5">
        <h2 id="guide-conditions" className="text-lead font-semibold tracking-[-0.01em]">{t.conditionsTitle}</h2>
        <ul className="mt-3 grid gap-2.5">
          {t.conditions.map((item) => (
            <li key={item} className="border-l-2 border-line pl-4 text-body text-ink text-pretty">{item}</li>
          ))}
        </ul>
        <Link
          href="/privacidade"
          className="mt-5 inline-flex items-center gap-2 text-meta font-medium text-signal-deep underline-offset-4 hover:underline"
        >
          <ShieldCheck aria-hidden className="size-4 text-signal" />
          {privacyTitle}
        </Link>
      </section>

      <a
        href="/assistente"
        className="mt-10 inline-flex h-11 items-center rounded-control bg-ink px-6 text-body font-medium text-white transition-colors hover:bg-signal-deep"
      >
        {t.open}
      </a>
    </article>
  );
}
