"use client";

import { Database, ShieldCheck } from "lucide-react";
import { useState } from "react";

import { useI18n } from "@/i18n/client";
import type { Answer, AnswerData, AnswerSource } from "@/lib/api-types";
import { excerpt, paragraphs, passageText, splitAnswer } from "@/lib/citations";
import { cellText, numberColumns } from "@/lib/data-cells";


type Highlight = { active: number | null; onActive: (number: number | null) => void };

/** Whether an answer has anything to show beside it: rows or passages. */
export function hasEvidence(answer: Answer): boolean {
  return Boolean((!answer.abstained && answer.data) || answer.sources.length);
}

// The answer reads like an annotated page: the text on the left, the
// passages it cites in the margin. Pointing at a citation lights up its
// passage, and the other way round, so every claim can be checked at once.
export function AnswerDocument({ answer }: { answer: Answer }) {
  // 0 stands for the database rows ([D1]); 1 and up for passages.
  const [active, setActive] = useState<number | null>(null);
  return (
    <article className="grid gap-10 lg:grid-cols-[minmax(0,40rem)_minmax(18rem,1fr)] lg:gap-14">
      <AnswerText answer={answer} active={active} onActive={setActive} />
      {hasEvidence(answer) ? (
        <div className="min-w-0 lg:pt-14">
          <AnswerEvidence answer={answer} active={active} onActive={setActive} />
        </div>
      ) : null}
    </article>
  );
}

/** How long the answer took, what it cites and what it read: numbers the backend sent. */
export function answerStats(answer: Answer): { seconds: number | null; sources: number; read: number; rows: boolean } {
  const data = answer.abstained ? null : (answer.data ?? null);
  const spent = Object.values(answer.timings_ms ?? {}).reduce((sum, value) => sum + (Number.isFinite(value) ? value : 0), 0);
  return {
    seconds: spent > 0 ? spent / 1000 : null,
    sources: data ? 1 : answer.sources.filter((source) => source.cited).length,
    read: data ? data.rows.length : answer.sources.length,
    rows: Boolean(data),
  };
}

function useSeconds() {
  const { locale } = useI18n();
  const format = new Intl.NumberFormat(locale, { minimumFractionDigits: 1, maximumFractionDigits: 1 });
  return (seconds: number) => format.format(seconds);
}

/** Time, sources and what was read, at the top of the evidence (AL51). */
export function AnswerStats({ answer }: { answer: Answer }) {
  const t = useI18n().t.assistant.stats;
  const seconds = useSeconds();
  const stats = answerStats(answer);
  if (answer.abstained) return null;
  const tiles = [
    ...(stats.seconds !== null ? [{ label: t.time, value: t.seconds(seconds(stats.seconds)) }] : []),
    { label: t.sources, value: String(stats.sources) },
    { label: stats.rows ? t.rows : t.passages, value: String(stats.read) },
  ];
  return (
    <dl aria-label={t.label} className="grid grid-cols-3 divide-x divide-line rounded-control border border-line bg-paper">
      {tiles.map((tile) => (
        <div key={tile.label} className="min-w-0 px-3 py-2.5">
          <dd className="text-lead font-semibold tabular-nums leading-tight text-ink">{tile.value}</dd>
          <dt className="mt-0.5 truncate text-[0.75rem] text-ink-faint">{tile.label}</dt>
        </div>
      ))}
    </dl>
  );
}

/** The question and the answer, with its citation marks. */
export function AnswerText({ answer, active, onActive }: { answer: Answer } & Highlight) {
  const t = useI18n().t.assistant;
  const seconds = useSeconds();
  const stats = answerStats(answer);
  const data = answer.abstained ? null : (answer.data ?? null);
  return (
    <div>
      <h2 className="text-question font-semibold tracking-[-0.02em] text-balance">{answer.question}</h2>

      {answer.abstained ? (
        <div className="mt-6 rounded-control bg-caution-wash px-5 py-4">
          <p className="font-semibold text-caution">{t.noAnswerTitle}</p>
          <p className="mt-1 font-reading text-answer text-ink">{answer.answer}</p>
        </div>
      ) : (
        <>
          <div lang={answer.language} className="mt-6 space-y-5 font-reading text-answer text-ink">
            {paragraphs(answer.answer).map((paragraph, index) => (
              <p key={index}>
                {splitAnswer(paragraph).map((piece, pieceIndex) =>
                  piece.kind === "text" ? (
                    <span key={pieceIndex}>{piece.text}</span>
                  ) : piece.kind === "data" ? (
                    <DataMark key={pieceIndex} active={active === 0} onActive={onActive} />
                  ) : (
                    <CitationMark
                      key={pieceIndex}
                      number={piece.number}
                      active={active === piece.number}
                      onActive={onActive}
                    />
                  ),
                )}
              </p>
            ))}
          </div>
          <p className="mt-6 flex flex-wrap items-center gap-x-3 gap-y-1 text-meta">
            {answer.verified ? (
              <span className="inline-flex items-center gap-1.5 font-medium text-checked">
                <ShieldCheck aria-hidden className="size-4" strokeWidth={2.2} />
                {data ? t.verifiedData : t.verified}
              </span>
            ) : null}
            <span className="text-ink-faint tabular-nums">
              {[
                ...(stats.seconds !== null ? [t.stats.seconds(seconds(stats.seconds))] : []),
                t.stats.sourcesCount(stats.sources),
                ...(stats.rows ? [t.stats.rowsCount(stats.read)] : []),
              ].join(" \u00b7 ")}
            </span>
          </p>
        </>
      )}
    </div>
  );
}

/** What the answer comes from: the rows read, or the passages cited and consulted. */
export function AnswerEvidence({ answer, active, onActive }: { answer: Answer } & Highlight) {
  const t = useI18n().t.assistant;
  const data = answer.abstained ? null : (answer.data ?? null);
  const cited = answer.sources.filter((source) => source.cited);
  const consulted = answer.sources.filter((source) => !source.cited);

  if (data) {
    return (
      <aside aria-label={t.data} className="min-w-0">
        <DataPanel data={data} active={active === 0} onActive={onActive} />
      </aside>
    );
  }
  if (!answer.sources.length) return null;
  return (
    <aside aria-label={t.sources}>
      {cited.length ? <SourceList title={t.sources} sources={cited} active={active} onActive={onActive} /> : null}
      {consulted.length ? (
        <div className={cited.length ? "mt-10" : undefined}>
          <SourceList title={t.sourcesConsulted} sources={consulted} active={active} onActive={onActive} quiet />
        </div>
      ) : null}
    </aside>
  );
}

const MARK =
  "ml-[0.15em] inline-flex min-w-[1.35em] -translate-y-[0.45em] items-center justify-center rounded-[4px] px-1 align-baseline font-sans text-[0.7rem] leading-[1.5] font-semibold no-underline transition-colors ";

function DataMark({ active, onActive }: { active: boolean; onActive: (number: number | null) => void }) {
  const t = useI18n().t.assistant;
  return (
    <a
      href="#dados"
      aria-label={t.dataCitation}
      onMouseEnter={() => onActive(0)}
      onMouseLeave={() => onActive(null)}
      onFocus={() => onActive(0)}
      onBlur={() => onActive(null)}
      className={MARK + (active ? "bg-signal text-white" : "bg-signal-wash text-signal-deep hover:bg-signal hover:text-white")}
    >
      <Database aria-hidden className="my-[0.2em] size-[1.15em]" strokeWidth={2.25} />
    </a>
  );
}

// The rows an answer comes from, as read, and the query that read them:
// the person can check every number, as with a passage.
function DataPanel({
  data,
  active,
  onActive,
}: {
  data: AnswerData;
  active: boolean;
  onActive: (number: number | null) => void;
}) {
  const { locale, t: all } = useI18n();
  const t = all.assistant;
  const numeric = numberColumns(data.rows, data.columns.length);
  return (
    <section
      id="dados"
      onMouseEnter={() => onActive(0)}
      onMouseLeave={() => onActive(null)}
      className={"scroll-mt-24 border-l-2 pl-4 transition-colors " + (active ? "border-signal" : "border-line-strong")}
    >
      <h3 className="text-meta font-semibold text-ink-soft">{t.data}</h3>
      <p className="mt-3 flex items-center gap-2 text-body font-medium text-ink">
        <Database aria-hidden className={"size-4 shrink-0 " + (active ? "text-signal" : "text-ink-faint")} strokeWidth={1.75} />
        <span className="truncate">{t.dataFrom(data.connection_name)}</span>
      </p>
      <p className="mt-0.5 pl-6 text-meta text-ink-faint">{t.dataRows(data.rows.length)}</p>

      <div className="mt-4 max-h-80 overflow-auto rounded-control border border-line bg-surface">
        <table className="w-full border-collapse text-left text-meta tabular-nums">
          <thead className="sticky top-0 bg-surface">
            <tr className="border-b border-line">
              {data.columns.map((column, index) => (
                <th
                  key={index}
                  scope="col"
                  className={"px-3 py-2 font-medium whitespace-nowrap text-ink-soft " + (numeric[index] ? "text-right" : "")}
                >
                  {column}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {data.rows.map((row, rowIndex) => (
              <tr key={rowIndex} className="border-b border-line last:border-0">
                {row.map((value, index) => (
                  <td
                    key={index}
                    className={"px-3 py-1.5 align-top whitespace-nowrap text-ink " + (numeric[index] ? "text-right" : "")}
                  >
                    {value === null || value === "" ? (
                      <span className="text-ink-faint">{t.dataEmpty}</span>
                    ) : (
                      cellText(value, locale)
                    )}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {data.truncated ? <p className="mt-2 text-meta text-ink-faint">{t.dataMore}</p> : null}

      <details className="mt-4 text-meta">
        <summary className="cursor-pointer font-medium text-signal">{t.dataQuery}</summary>
        <p className="mt-2 text-ink-faint">{t.dataQueryHint}</p>
        <pre className="mt-2 overflow-x-auto rounded-control bg-paper px-3 py-2 font-mono text-[0.8125rem] leading-relaxed whitespace-pre-wrap text-ink">
          {data.sql}
        </pre>
      </details>
    </section>
  );
}

function CitationMark({
  number,
  active,
  onActive,
}: {
  number: number;
  active: boolean;
  onActive: (number: number | null) => void;
}) {
  const t = useI18n().t.assistant;
  return (
    <a
      href={`#fonte-${number}`}
      aria-label={t.source(number)}
      onMouseEnter={() => onActive(number)}
      onMouseLeave={() => onActive(null)}
      onFocus={() => onActive(number)}
      onBlur={() => onActive(null)}
      className={
        MARK +
        (active ? "bg-signal text-white" : "bg-signal-wash text-signal-deep hover:bg-signal hover:text-white")
      }
    >
      {number}
    </a>
  );
}

function SourceList({
  title,
  sources,
  active,
  onActive,
  quiet = false,
}: {
  title: string;
  sources: AnswerSource[];
  active: number | null;
  onActive: (number: number | null) => void;
  quiet?: boolean;
}) {
  return (
    <section>
      <h3 className="text-meta font-semibold text-ink-soft">{title}</h3>
      <ol className="mt-4 space-y-5">
        {sources.map((source) => {
          const lit = active === source.number;
          return (
            <li
              key={source.chunk_id}
              id={`fonte-${source.number}`}
              onMouseEnter={() => onActive(source.number)}
              onMouseLeave={() => onActive(null)}
              className={
                "scroll-mt-24 border-l-2 pl-4 transition-colors " +
                (lit ? "border-signal" : quiet ? "border-line" : "border-line-strong")
              }
            >
              <p className="flex gap-2 text-body leading-snug">
                <span
                  className={
                    "font-semibold tabular-nums " + (lit ? "text-signal" : quiet ? "text-ink-faint" : "text-ink-soft")
                  }
                >
                  {source.number}
                </span>
                <span className={quiet ? "text-ink-soft" : "font-medium text-ink"}>{source.title}</span>
              </p>
              {source.heading ? (
                <p className="mt-0.5 pl-5 text-meta text-ink-faint">{source.heading}</p>
              ) : quiet ? (
                // Without a section, a few words tell passages of one document apart.
                <p className="mt-0.5 pl-5 text-meta text-ink-faint">{excerpt(source.snippet)}</p>
              ) : null}
              {!quiet ? (
                <blockquote className="mt-2 pl-5 font-reading text-[0.9375rem] leading-relaxed text-ink-soft">
                  {passageText(source.snippet, source.heading)}
                </blockquote>
              ) : null}
            </li>
          );
        })}
      </ol>
    </section>
  );
}
