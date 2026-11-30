"use client";

import { ArrowUpRight, FileText } from "lucide-react";
import Link from "next/link";

import { useI18n } from "@/i18n/client";
import type { Answer, AnswerSource } from "@/lib/api-types";

const MAX_SECTIONS = 4;

function plain(value: string): string {
  return value.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase().replace(/\s+/g, " ").trim();
}

/**
 * Other sections of the documents the answer cites, among the passages
 * the assistant already read (AL52). No model: every one exists, is on
 * the subject and is a passage the person may open. One per heading, never
 * a heading the answer already cites.
 */
export function relatedSections(answer: Answer): AnswerSource[] {
  if (answer.abstained) return [];
  const cited = answer.sources.filter((source) => source.cited);
  const documents = new Set(cited.map((source) => source.document_id));
  const seen = new Set(cited.map((source) => plain(source.heading ?? "")).filter(Boolean));
  const found: AnswerSource[] = [];
  for (const source of answer.sources) {
    if (source.cited || !documents.has(source.document_id) || !source.heading?.trim()) continue;
    const key = plain(source.heading);
    if (seen.has(key)) continue;
    seen.add(key);
    found.push(source);
    if (found.length === MAX_SECTIONS) break;
  }
  return found;
}

export function MoreInDocuments({ organizationId, answer }: { organizationId: string; answer: Answer }) {
  const t = useI18n().t.assistant.more;
  const sections = relatedSections(answer);
  if (!sections.length) return null;
  const several = new Set(sections.map((section) => section.document_id)).size > 1;

  return (
    <section aria-labelledby="more-title" className="mt-8 max-w-[40rem]">
      <h3 id="more-title" className="text-meta font-medium text-ink-faint">
        {t.title}
      </h3>
      <p className="mt-0.5 text-[0.75rem] text-ink-faint">{t.hint}</p>
      <ul className="mt-2 border-t border-line">
        {sections.map((section) => (
          <li key={section.chunk_id} className="border-b border-line">
            <Link
              href={`/documentos/${section.document_id}?org=${encodeURIComponent(organizationId)}&passage=${section.chunk_id}`}
              className="group flex items-center gap-3 py-2.5 text-body text-ink-soft transition-colors hover:text-ink"
            >
              <FileText aria-hidden className="size-4 shrink-0 text-ink-faint group-hover:text-signal" strokeWidth={1.75} />
              <span className="min-w-0 flex-1">
                <span className="block truncate">{section.heading}</span>
                {several ? <span className="block truncate text-meta text-ink-faint">{section.title}</span> : null}
              </span>
              <ArrowUpRight aria-hidden className="size-4 shrink-0 opacity-0 transition-opacity group-hover:opacity-100" />
            </Link>
          </li>
        ))}
      </ul>
    </section>
  );
}
