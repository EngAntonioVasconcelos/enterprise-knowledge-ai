"use client";

import { CalendarClock } from "lucide-react";
import Link from "next/link";
import { useMemo, useState, useTransition } from "react";

import type { NewTask, TaskFailure } from "@/app/(app)/tarefas/actions";
import { browserTimeZone, hourLabel, scheduleText, weekdayNames } from "@/components/tasks/schedule";
import { useI18n } from "@/i18n/client";
import type { Task, TaskFrequency } from "@/lib/api-types";

export type CreateTask = (organizationId: string, task: NewTask) => Promise<{ task: Task } | { failure: TaskFailure }>;

const HOURS = Array.from({ length: 24 }, (_, hour) => hour);
const field =
  "h-9 rounded-control border border-line-strong bg-surface px-2.5 text-body text-ink outline-none focus-visible:ring-2 focus-visible:ring-signal";

/**
 * Asks the same question again, daily or weekly (ADR-009, Phase 2b). The
 * person picks the schedule; nothing is created until they press Schedule.
 */
export function ScheduleAction({
  organizationId,
  question,
  language,
  create,
}: {
  organizationId: string;
  question: string;
  language: string;
  create: CreateTask;
}) {
  const { locale, t: all } = useI18n();
  const t = all.assistant.schedule;
  const days = useMemo(() => weekdayNames(locale), [locale]);
  const zone = useMemo(() => browserTimeZone(), []);
  const [open, setOpen] = useState(false);
  const [frequency, setFrequency] = useState<TaskFrequency>("weekly");
  const [weekday, setWeekday] = useState(0);
  const [hour, setHour] = useState(8);
  const [outcome, setOutcome] = useState<{ task: Task } | { failure: TaskFailure } | null>(null);
  const [pending, startTransition] = useTransition();

  if (outcome && "task" in outcome) {
    const { task } = outcome;
    return (
      <p role="status" className="mt-4 flex flex-wrap items-center gap-x-2 text-body text-ink-soft">
        <CalendarClock aria-hidden className="size-4 text-signal" />
        {t.done} {scheduleText(all.tasks, locale, task.frequency, task.weekday, task.hour)}.
        <Link href={`/tarefas?org=${organizationId}`} className="font-medium text-signal-deep underline underline-offset-2">
          {t.openTasks}
        </Link>
      </p>
    );
  }

  if (!open) {
    return (
      <button
        type="button"
        onClick={() => setOpen(true)}
        className="mt-4 inline-flex h-9 items-center gap-2 rounded-control border border-line bg-surface px-3.5 text-body font-medium text-ink transition-colors hover:border-signal hover:text-signal-deep"
      >
        <CalendarClock aria-hidden className="size-4 text-signal" />
        {t.open}
      </button>
    );
  }

  const submit = () =>
    startTransition(async () =>
      setOutcome(
        await create(organizationId, {
          question,
          language,
          frequency,
          weekday: frequency === "weekly" ? weekday : null,
          hour,
          timeZone: zone,
        }),
      ),
    );

  return (
    <section aria-label={t.title} className="mt-4 rounded-control border border-line bg-surface px-5 py-4">
      <h3 className="flex items-center gap-2 text-body font-semibold">
        <CalendarClock aria-hidden className="size-5 text-signal" />
        {t.title}
      </h3>
      <div className="mt-4 flex flex-wrap items-end gap-4">
        <fieldset>
          <legend className="text-meta text-ink-soft">{t.frequency}</legend>
          <div className="mt-1.5 inline-flex rounded-control border border-line-strong p-0.5">
            {(["daily", "weekly"] as const).map((value) => (
              <label
                key={value}
                className={
                  "cursor-pointer rounded-[4px] px-3 py-1.5 text-body has-[:focus-visible]:ring-2 has-[:focus-visible]:ring-signal " +
                  (frequency === value ? "bg-ink text-white" : "text-ink-soft hover:text-ink")
                }
              >
                <input
                  type="radio"
                  name="frequency"
                  value={value}
                  checked={frequency === value}
                  onChange={() => setFrequency(value)}
                  className="sr-only"
                />
                {t[value]}
              </label>
            ))}
          </div>
        </fieldset>
        {frequency === "weekly" ? (
          <label className="grid gap-1.5 text-meta text-ink-soft">
            {t.weekday}
            <select value={weekday} onChange={(event) => setWeekday(Number(event.target.value))} className={field}>
              {days.map((name, day) => (
                <option key={day} value={day}>
                  {name}
                </option>
              ))}
            </select>
          </label>
        ) : null}
        <label className="grid gap-1.5 text-meta text-ink-soft">
          {t.hour}
          <select value={hour} onChange={(event) => setHour(Number(event.target.value))} className={field}>
            {HOURS.map((value) => (
              <option key={value} value={value}>
                {hourLabel(value)}
              </option>
            ))}
          </select>
        </label>
      </div>
      <p className="mt-2 text-meta text-ink-faint">
        {t.zone} {zone}
      </p>
      <div className="mt-4 flex flex-wrap items-center gap-3">
        <button
          type="button"
          onClick={submit}
          disabled={pending}
          className="h-9 rounded-control bg-ink px-4 text-body font-medium text-white transition-colors hover:bg-signal-deep disabled:cursor-not-allowed disabled:bg-line-strong"
        >
          {pending ? t.working : t.save}
        </button>
        <button
          type="button"
          onClick={() => setOpen(false)}
          disabled={pending}
          className="h-9 rounded-control px-3 text-body font-medium text-ink-soft hover:text-ink"
        >
          {t.cancel}
        </button>
      </div>
      {outcome && "failure" in outcome ? (
        <p role="status" className="mt-3 text-body text-caution">
          {t[outcome.failure]}
        </p>
      ) : (
        <p className="mt-3 text-meta text-ink-faint">{t.note}</p>
      )}
    </section>
  );
}
