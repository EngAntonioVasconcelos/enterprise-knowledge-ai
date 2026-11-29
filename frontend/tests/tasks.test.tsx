import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

vi.mock("next/navigation", () => ({ useSearchParams: () => new URLSearchParams("") }));

import { ScheduleAction } from "@/components/assistant/ScheduleAction";
import { AlertsBell } from "@/components/shell/AlertsBell";
import { scheduleText, weekdayNames } from "@/components/tasks/schedule";
import { TasksView } from "@/components/tasks/TasksView";
import type { Task } from "@/lib/api-types";

const ORG = "11111111-1111-4111-8111-111111111111";
const TASK: Task = {
  id: "33333333-3333-4333-8333-333333333333",
  question: "quantas faturas pendentes?",
  language: "pt",
  frequency: "weekly",
  weekday: 0,
  hour: 8,
  time_zone: "Europe/Lisbon",
  enabled: true,
  stopped_reason: null,
  next_run_at: "2026-11-30T08:00:00Z",
  last_run: null,
};

describe("scheduled tasks", () => {
  it("says a schedule in words", () => {
    expect(weekdayNames("pt-PT")[0]).toBe("segunda-feira");
    expect(scheduleText({ daily: "Di\u00e1ria", weekly: "Semanal" }, "pt-PT", "weekly", 0, 8)).toBe(
      "Semanal: segunda-feira, 08:00",
    );
    expect(scheduleText({ daily: "Di\u00e1ria", weekly: "Semanal" }, "pt-PT", "daily", null, 18)).toBe("Di\u00e1ria: 18:00");
  });

  it("creates a task only when the person presses Schedule, with the schedule they chose", async () => {
    const create = vi.fn().mockResolvedValue({ task: { ...TASK, frequency: "daily", weekday: null, hour: 9 } });
    render(<ScheduleAction organizationId={ORG} question="quantas faturas pendentes?" language="pt" create={create} />);

    await userEvent.click(screen.getByRole("button", { name: "Repetir esta pergunta" }));
    await userEvent.click(screen.getByText("Todos os dias"));
    await userEvent.selectOptions(screen.getByLabelText("Hora"), "9");
    expect(create).not.toHaveBeenCalled();

    await userEvent.click(screen.getByRole("button", { name: "Agendar" }));
    expect(create).toHaveBeenCalledWith(
      ORG,
      expect.objectContaining({ question: "quantas faturas pendentes?", frequency: "daily", weekday: null, hour: 9 }),
    );
    expect(await screen.findByRole("status")).toHaveTextContent("Agendada. Di\u00e1ria: 09:00.");
    expect(screen.getByRole("link", { name: "Ver em Tarefas" })).toHaveAttribute("href", `/tarefas?org=${ORG}`);
  });

  it("explains the limit of five tasks", async () => {
    const create = vi.fn().mockResolvedValue({ failure: "limit" });
    render(<ScheduleAction organizationId={ORG} question="q" language="pt" create={create} />);
    await userEvent.click(screen.getByRole("button", { name: "Repetir esta pergunta" }));
    await userEvent.click(screen.getByRole("button", { name: "Agendar" }));
    expect(await screen.findByRole("status")).toHaveTextContent("J\u00e1 tens 5 tarefas ativas.");
  });

  it("lists the person's tasks, pauses one, shows its results and asks before deleting", async () => {
    const actions = {
      setEnabled: vi.fn().mockResolvedValue({ task: { ...TASK, enabled: false } }),
      remove: vi.fn().mockResolvedValue({ done: true }),
      runs: vi.fn().mockResolvedValue([
        {
          id: "r1",
          status: "answered",
          answer: "Existem 55 faturas pendentes [D1].",
          verified: true,
          language: "pt",
          sources: [],
          data: { connection_name: "Vendas", columns: ["n"], rows: [[55]] },
          error: null,
          created_at: "2026-11-30T08:00:05Z",
        },
      ]),
    };
    render(<TasksView organizationId={ORG} tasks={[TASK]} actions={actions} />);
    expect(screen.getByRole("heading", { name: "quantas faturas pendentes?" })).toBeInTheDocument();
    expect(screen.getByText("Semanal: segunda-feira, 08:00")).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: "Pausar" }));
    expect(actions.setEnabled).toHaveBeenCalledWith(ORG, TASK.id, false);
    expect(await screen.findByText("Em pausa")).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: "Ver resultados" }));
    expect(await screen.findByText("Existem 55 faturas pendentes.")).toBeInTheDocument();
    expect(screen.getByText("Dados: Vendas")).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: "Apagar" }));
    expect(actions.remove).not.toHaveBeenCalled();
    await userEvent.click(screen.getByRole("group", { name: "Apagar esta tarefa e os seus resultados?" }).querySelector("button")!);
    await waitFor(() => expect(screen.queryByText("quantas faturas pendentes?")).not.toBeInTheDocument());
    expect(screen.getByText("Ainda n\u00e3o tens tarefas.")).toBeInTheDocument();
  });

  it("shows alerts without the answer and marks them read when opened", async () => {
    const loaders = {
      load: vi.fn().mockResolvedValue({
        alerts: [
          { id: "a1", kind: "task_done", task_id: TASK.id, run_id: "r1", question: TASK.question, read: false, created_at: "2026-11-30T08:00:05Z" },
        ],
        unread: 1,
      }),
      markRead: vi.fn().mockResolvedValue(undefined),
    };
    render(<AlertsBell fallback={ORG} loaders={loaders} />);
    const bell = await screen.findByRole("button", { name: "Alertas, 1 por ler" });
    await userEvent.click(bell);
    expect(await screen.findByRole("menuitem", { name: /Uma tarefa correu/ })).toHaveAttribute(
      "href",
      `/tarefas?org=${ORG}&task=${TASK.id}`,
    );
    expect(loaders.markRead).toHaveBeenCalledWith(ORG);
  });

  it("asks for alerts again only for another organization, not when the page renders again", async () => {
    const first = { load: vi.fn().mockResolvedValue({ alerts: [], unread: 0 }), markRead: vi.fn() };
    const { rerender } = render(<AlertsBell fallback={ORG} loaders={first} />);
    await waitFor(() => expect(first.load).toHaveBeenCalledTimes(1));
    // A new render brings new functions: the bell must not ask again (it did, without end).
    const second = { load: vi.fn().mockResolvedValue({ alerts: [], unread: 0 }), markRead: vi.fn() };
    rerender(<AlertsBell fallback={ORG} loaders={second} />);
    rerender(<AlertsBell fallback={ORG} loaders={{ ...second }} />);
    await new Promise((resolve) => setTimeout(resolve, 50));
    expect(first.load).toHaveBeenCalledTimes(1);
    expect(second.load).not.toHaveBeenCalled();
  });
});
