import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { AnswerStats, AnswerText, answerStats } from "@/components/assistant/AnswerDocument";
import { ReportAction } from "@/components/assistant/ReportAction";
import type { Answer } from "@/lib/api-types";

const ORG = "11111111-1111-4111-8111-111111111111";

const source = (number: number, cited: boolean) => ({
  number,
  cited,
  chunk_id: `c${number}`,
  document_id: "d",
  version_id: "v",
  title: "Manual",
  heading: null,
  snippet: "Cada colaborador tem 25 dias.",
  start_char: 0,
  end_char: 10,
});

const documents: Answer = {
  question: "Quantos dias de f\u00e9rias tenho?",
  answer: "Tens 25 dias [1] [3].",
  abstained: false,
  verified: true,
  sources: [source(1, true), source(2, false), source(3, true), source(4, false), source(5, false)],
  prompt_id: "p",
  model: null,
  note: null,
  timings_ms: { retrieve: 300, generate: 1200, check: 300 },
};

const data: Answer = {
  ...documents,
  question: "Quantas faturas pendentes por regi\u00e3o?",
  answer: "Existem 11 em cada regi\u00e3o [D1].",
  sources: [],
  data: {
    connection_id: "x",
    connection_name: "Vendas (exemplo)",
    sql: "SELECT 1",
    columns: ["regiao", "n"],
    rows: [["Norte", 11], ["Algarve", 11], ["Alentejo", 11], ["Lisboa", 11], ["Centro", 11]],
    truncated: false,
  },
};

describe("answer summary (AL51)", () => {
  it("counts only what the backend sent", () => {
    expect(answerStats(documents)).toEqual({ seconds: 1.8, sources: 2, read: 5, rows: false });
    expect(answerStats(data)).toEqual({ seconds: 1.8, sources: 1, read: 5, rows: true });
    expect(answerStats({ ...documents, timings_ms: {} }).seconds).toBeNull();
  });

  it("puts time, sources and rows beside the seal", () => {
    render(<AnswerText answer={data} active={null} onActive={() => {}} />);
    expect(screen.getByText("Verificada nos dados")).toBeInTheDocument();
    expect(screen.getByText("1,8 s \u00b7 1 fonte \u00b7 5 linhas lidas")).toBeInTheDocument();
  });

  it("shows three tiles at the top of the evidence", () => {
    render(<AnswerStats answer={documents} />);
    expect(screen.getByText("Tempo")).toBeInTheDocument();
    expect(screen.getByText("Fontes citadas")).toBeInTheDocument();
    expect(screen.getByText("Passagens consultadas")).toBeInTheDocument();
  });

  it("shows nothing for an answer refused as unsafe", () => {
    const { container } = render(<AnswerStats answer={{ ...documents, abstained: true }} />);
    expect(container).toBeEmptyDOMElement();
  });
});

describe("report in the action bar", () => {
  it("is a button first and saves nothing until Save", async () => {
    const decide = vi.fn().mockResolvedValue({ status: "done" });
    render(
      <ReportAction
        organizationId={ORG}
        action={{ id: "22222222-2222-4222-8222-222222222222", kind: "save_report", preview: "Guardar como relat\u00f3rio privado.", expires_at: "2026-12-01T00:00:00Z" }}
        decide={decide}
        compact
      />,
    );
    expect(screen.queryByText("Guardar como relat\u00f3rio privado.")).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Guardar relat\u00f3rio" }));
    expect(screen.getByText("Guardar como relat\u00f3rio privado.")).toBeInTheDocument();
    expect(decide).not.toHaveBeenCalled();
    await userEvent.click(screen.getByRole("button", { name: "Guardar" }));
    expect(decide).toHaveBeenCalledWith(ORG, "22222222-2222-4222-8222-222222222222", "confirm");
  });
});
