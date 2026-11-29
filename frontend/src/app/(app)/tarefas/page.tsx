import type { Metadata } from "next";
import { redirect } from "next/navigation";

import { loadRuns, removeTask, setTaskEnabled } from "@/app/(app)/tarefas/actions";
import { AccessProblem } from "@/components/shell/AccessProblem";
import { TasksView } from "@/components/tasks/TasksView";
import { getMessages } from "@/i18n/server";
import { loadOrganizations } from "@/lib/organizations";
import { loadTasks } from "@/lib/tasks";

export async function generateMetadata(): Promise<Metadata> {
  const { t } = await getMessages();
  return { title: t.tasks.title };
}

export default async function TasksPage({ searchParams }: { searchParams: Promise<{ org?: string; task?: string }> }) {
  const [{ org, task }, result, { t }] = await Promise.all([searchParams, loadOrganizations(), getMessages()]);
  if ("problem" in result) return <AccessProblem t={t} problem={result.problem} retry="/tarefas" />;

  const { organizations } = result;
  const active = organizations.find((o) => o.id === org) ?? organizations[0];
  if (!active) redirect("/assistente");

  const tasks = await loadTasks(active.id);
  if (!tasks) return <AccessProblem t={t} problem="unavailable" retry={`/tarefas?org=${active.id}`} />;

  return (
    <div className="mx-auto w-full max-w-5xl px-5 py-8 sm:px-8 lg:px-12 lg:py-12">
      <TasksView
        key={active.id}
        organizationId={active.id}
        tasks={tasks}
        opened={typeof task === "string" ? task : null}
        actions={{ setEnabled: setTaskEnabled, remove: removeTask, runs: loadRuns }}
      />
    </div>
  );
}
