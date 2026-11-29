"use client";

import { CalendarClock } from "lucide-react";
import Link from "next/link";
import { useEffect, useRef, useState, useTransition } from "react";

import type { TaskFailure } from "@/app/(app)/tarefas/actions";
import { scheduleText } from "@/components/tasks/schedule";
import { useI18n } from "@/i18n/client";
import type { Task, TaskRun } from "@/lib/api-types";

export type TaskActions = {
  setEnabled: (organizationId: string, taskId: string, enabled: boolean) => Promise<{ task: Task } | { failure: TaskFailure }>;
  remove: (organizationId: string, taskId: string) => Promise<{ done: boolean }>;
  runs: (organizationId: string, taskId: string) => Promise<TaskRun[] | null>;
};

function when(locale: string, iso: string): string {
  return new Intl.DateTimeFormat(locale, { dateStyle: "medium", timeStyle: "short" }).format(new Date(iso));
}

// Citation marks read as noise outside the assistant: [1], [D1].
function plain(answer: string): string {
  return answer.replace(/\s*\[(?:D?\d+)\]/g, "");
}

/** The person's own scheduled questions, what they last answered, and the controls. */
export function TasksView({
  organizationId,
  tasks: initial,
  opened = null,
  actions,
}: {
  organizationId: string;
  tasks: Task[];
  /** A task to show open, from an alert. */
  opened?: string | null;
  actions: TaskActions;
}) {
  const { t: all } = useI18n();
  const t = all.tasks;
  const [tasks, setTasks] = useState(initial);

  return (
    <div>
      <h1 className="text-[2rem] leading-[1.15] font-semibold tracking-[-0.02em]">{t.title}</h1>
      <p className="mt-2 max-w-[44rem] text-lead text-ink-soft text-pretty">{t.lead}</p>

      {tasks.length === 0 ? (
        <div className="mt-10">
          <h2 className="text-lead font-semibold">{t.empty}</h2>
          <p className="mt-1 text-body text-ink-soft">{t.emptyHint}</p>
          <Link
            href={`/assistente?org=${organizationId}`}
            className="mt-5 inline-flex h-10 items-center rounded-control bg-ink px-4 text-body font-medium text-white hover:bg-signal-deep"
          >
            {t.goAsk}
          </Link>
        </div>
      ) : (
        <ul className="mt-8 grid gap-4">
          {tasks.map((task) => (
            <TaskItem
              key={task.id}
              organizationId={organizationId}
              task={task}
              startOpen={task.id === opened}
              actions={actions}
              onChange={(next) => setTasks((list) => list.map((item) => (item.id === next.id ? next : item)))}
              onRemoved={() => setTasks((list) => list.filter((item) => item.id !== task.id))}
            />
          ))}
        </ul>
      )}
    </div>
  );
}

function TaskItem({
  organizationId,
  task,
  startOpen,
  actions,
  onChange,
  onRemoved,
}: {
  organizationId: string;
  task: Task;
  startOpen: boolean;
  actions: TaskActions;
  onChange: (task: Task) => void;
  onRemoved: () => void;
}) {
  const { locale, t: all } = useI18n();
  const t = all.tasks;
  const [pending, startTransition] = useTransition();
  const [problem, setProblem] = useState<TaskFailure | null>(null);
  const [confirming, setConfirming] = useState(false);
  const [runs, setRuns] = useState<TaskRun[] | null | "closed">(startOpen ? null : "closed");
  const item = useRef<HTMLLIElement>(null);

  const load = () =>
    startTransition(async () => {
      setRuns(await actions.runs(organizationId, task.id));
    });
  // Opened from an alert: show its results and bring it into view, once.
  const opened = useRef(false);
  useEffect(() => {
    if (!startOpen || opened.current) return;
    opened.current = true;
    item.current?.scrollIntoView({ block: "center" });
    startTransition(async () => setRuns(await actions.runs(organizationId, task.id)));
  }, [startOpen, actions, organizationId, task.id]);

  const toggle = () =>
    startTransition(async () => {
      const outcome = await actions.setEnabled(organizationId, task.id, !task.enabled);
      if ("task" in outcome) {
        setProblem(null);
        onChange(outcome.task);
      } else setProblem(outcome.failure);
    });

  const remove = () =>
    startTransition(async () => {
      if ((await actions.remove(organizationId, task.id)).done) onRemoved();
      else setProblem("unavailable");
    });

  const last = task.last_run;
  const lastText = last
    ? `${{ answered: t.lastAnswered, no_answer: t.lastNoAnswer, failed: t.lastFailed }[last.status]}, ${when(locale, last.created_at)}`
    : t.never;

  return (
    <li ref={item} className="rounded-control border border-line bg-surface px-5 py-4">
      <div className="flex flex-wrap items-start justify-between gap-x-6 gap-y-3">
        <div className="min-w-0 flex-1">
          <h2 className="text-body font-semibold text-ink text-pretty">{task.question}</h2>
          <p className="mt-1 flex flex-wrap items-center gap-x-2 text-meta text-ink-soft">
            <CalendarClock aria-hidden className="size-4 text-signal" />
            {scheduleText(t, locale, task.frequency, task.weekday, task.hour)}
            <span className="text-ink-faint">
              {t.timeZone} {task.time_zone}
            </span>
          </p>
          <p className="mt-1 flex flex-wrap gap-x-4 text-meta text-ink-faint">
            <span className={task.stopped_reason ? "text-caution" : undefined}>
              {task.stopped_reason
                ? t.stopped
                : task.enabled
                  ? `${t.next}: ${when(locale, task.next_run_at)}`
                  : t.paused}
            </span>
            <span>{lastText}</span>
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => (runs === "closed" ? load() : setRuns("closed"))}
            disabled={pending}
            className="h-8 rounded-control border border-line px-3 text-meta font-medium text-ink hover:border-signal hover:text-signal-deep"
          >
            {runs === "closed" ? t.showRuns : t.hideRuns}
          </button>
          <button
            type="button"
            onClick={toggle}
            disabled={pending}
            className="h-8 rounded-control border border-line px-3 text-meta font-medium text-ink hover:border-signal hover:text-signal-deep"
          >
            {task.enabled ? t.pause : t.resume}
          </button>
          <button
            type="button"
            onClick={() => setConfirming(true)}
            disabled={pending}
            className="h-8 rounded-control px-3 text-meta font-medium text-ink-soft hover:text-ink"
          >
            {t.remove}
          </button>
        </div>
      </div>

      {confirming ? (
        <div role="group" aria-label={t.removeConfirm} className="mt-3 flex flex-wrap items-center gap-3 border-t border-line pt-3">
          <p className="text-body text-ink">{t.removeConfirm}</p>
          <button
            type="button"
            onClick={remove}
            disabled={pending}
            className="h-8 rounded-control bg-ink px-3 text-meta font-medium text-white hover:bg-signal-deep"
          >
            {t.removeYes}
          </button>
          <button type="button" onClick={() => setConfirming(false)} className="h-8 px-2 text-meta font-medium text-ink-soft">
            {t.removeNo}
          </button>
        </div>
      ) : null}

      {problem ? (
        <p role="status" className="mt-3 text-body text-caution">
          {t[problem === "limit" ? "limit" : "unavailable"]}
        </p>
      ) : null}

      {runs !== "closed" ? <Runs runs={runs} /> : null}
    </li>
  );
}

function Runs({ runs }: { runs: TaskRun[] | null }) {
  const { locale, t: all } = useI18n();
  const t = all.tasks;
  if (runs === null) return null;
  if (runs.length === 0) return <p className="mt-4 border-t border-line pt-3 text-body text-ink-soft">{t.noRuns}</p>;
  return (
    <ol className="mt-4 grid gap-4 border-t border-line pt-4">
      {runs.slice(0, 5).map((run) => (
        <li key={run.id} className="border-l-2 border-line pl-4">
          <p className="text-meta text-ink-faint">{when(locale, run.created_at)}</p>
          {run.status === "failed" ? (
            <p className="mt-1 text-body text-caution">{t.runFailed}</p>
          ) : (
            <p lang={run.language} className="mt-1 font-reading text-body text-ink">
              {plain(run.answer)}
            </p>
          )}
          {run.sources.length ? (
            <p className="mt-1 text-meta text-ink-soft">
              {t.sources}: {run.sources.map((source) => source.title).join(", ")}
            </p>
          ) : null}
          {run.data ? (
            <p className="mt-1 text-meta text-ink-soft">
              {t.data}: {run.data.connection_name}
            </p>
          ) : null}
        </li>
      ))}
    </ol>
  );
}
