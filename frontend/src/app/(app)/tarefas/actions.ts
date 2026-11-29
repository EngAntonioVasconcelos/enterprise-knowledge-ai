"use server";

import { revalidatePath } from "next/cache";

import type { Alert, Task, TaskFrequency, TaskRun } from "@/lib/api-types";
import { backendFetch } from "@/lib/backend";

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const LANGUAGES = new Set(["pt", "en", "fr"]);

export type TaskFailure = "limit" | "invalid" | "unavailable";
export type NewTask = {
  question: string;
  language: string;
  frequency: TaskFrequency;
  weekday: number | null;
  hour: number;
  timeZone: string;
};

function failure(status: number): TaskFailure {
  if (status === 409) return "limit";
  if (status === 400 || status === 422) return "invalid";
  return "unavailable";
}

async function call(path: string, init?: RequestInit): Promise<Response | null> {
  try {
    return await backendFetch(path, init);
  } catch {
    return null;
  }
}

/**
 * Asks a question again on the schedule the person chose (ADR-009, Phase 2b).
 * Only their press on Schedule calls this; the model never does.
 */
export async function createTask(
  organizationId: string,
  task: NewTask,
): Promise<{ task: Task } | { failure: TaskFailure }> {
  const valid =
    UUID.test(organizationId) &&
    typeof task.question === "string" &&
    task.question.trim().length > 0 &&
    task.question.length <= 500 &&
    (task.frequency === "daily" || task.frequency === "weekly") &&
    Number.isInteger(task.hour) &&
    task.hour >= 0 &&
    task.hour <= 23 &&
    (task.frequency === "daily" ? task.weekday === null : Number.isInteger(task.weekday)) &&
    typeof task.timeZone === "string" &&
    task.timeZone.length > 0 &&
    task.timeZone.length <= 64;
  if (!valid) return { failure: "invalid" };
  const response = await call(`/organizations/${organizationId}/tasks/`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      question: task.question.trim(),
      language: LANGUAGES.has(task.language) ? task.language : "pt",
      frequency: task.frequency,
      weekday: task.frequency === "weekly" ? task.weekday : null,
      hour: task.hour,
      time_zone: task.timeZone,
    }),
  });
  if (!response) return { failure: "unavailable" };
  if (!response.ok) return { failure: failure(response.status) };
  revalidatePath("/tarefas");
  return { task: (await response.json()) as Task };
}

/** Pauses a task or starts it again. */
export async function setTaskEnabled(
  organizationId: string,
  taskId: string,
  enabled: boolean,
): Promise<{ task: Task } | { failure: TaskFailure }> {
  if (!UUID.test(organizationId) || !UUID.test(taskId)) return { failure: "invalid" };
  const response = await call(`/organizations/${organizationId}/tasks/${taskId}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ enabled: Boolean(enabled) }),
  });
  if (!response) return { failure: "unavailable" };
  if (!response.ok) return { failure: failure(response.status) };
  revalidatePath("/tarefas");
  return { task: (await response.json()) as Task };
}

/** Deletes a task with its results. Already gone is what the person wanted. */
export async function removeTask(organizationId: string, taskId: string): Promise<{ done: boolean }> {
  if (!UUID.test(organizationId) || !UUID.test(taskId)) return { done: false };
  const response = await call(`/organizations/${organizationId}/tasks/${taskId}`, { method: "DELETE" });
  const done = Boolean(response && (response.ok || response.status === 404));
  if (done) revalidatePath("/tarefas");
  return { done };
}

/** What the latest runs of a task answered, newest first; null if unavailable. */
export async function loadRuns(organizationId: string, taskId: string): Promise<TaskRun[] | null> {
  if (!UUID.test(organizationId) || !UUID.test(taskId)) return null;
  const response = await call(`/organizations/${organizationId}/tasks/${taskId}/runs`);
  return response?.ok ? ((await response.json()) as TaskRun[]) : null;
}

/** The person's alerts and how many are unread; null if unavailable. */
export async function loadAlerts(organizationId: string): Promise<{ alerts: Alert[]; unread: number } | null> {
  if (!UUID.test(organizationId)) return null;
  const response = await call(`/organizations/${organizationId}/alerts/`);
  return response?.ok ? ((await response.json()) as { alerts: Alert[]; unread: number }) : null;
}

export async function markAlertsRead(organizationId: string): Promise<void> {
  if (!UUID.test(organizationId)) return;
  await call(`/organizations/${organizationId}/alerts/read`, { method: "POST" });
}
