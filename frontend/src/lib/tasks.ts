import "server-only";

import type { Task } from "@/lib/api-types";
import { backendFetch } from "@/lib/backend";

/** The signed-in person's own tasks; null if unavailable. */
export async function loadTasks(organizationId: string): Promise<Task[] | null> {
  try {
    const response = await backendFetch(`/organizations/${organizationId}/tasks/`);
    return response.ok ? ((await response.json()) as Task[]) : null;
  } catch {
    return null;
  }
}
