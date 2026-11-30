import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { FeedbackBar, type GiveFeedback } from "@/components/assistant/FeedbackBar";
import type { Answer } from "@/lib/api-types";

const ORG = "11111111-1111-4111-8111-111111111111";
const ANSWER_ID = "22222222-2222-4222-8222-222222222222";

const answer: Answer = {
  question: "Quantos dias de f\u00e9rias tenho?",
  answer: "Tens 22 dias \u00fateis [1].",
  abstained: false,
  verified: true,
  sources: [],
  prompt_id: "p",
  model: null,
  note: null,
  timings_ms: {},
  answer_id: ANSWER_ID,
};

describe("FeedbackBar", () => {
  it("sends 'useful' in one click and thanks the person", async () => {
    const give = vi.fn<GiveFeedback>().mockResolvedValue({ ok: true });
    render(<FeedbackBar organizationId={ORG} answer={answer} give={give} />);
    await userEvent.click(screen.getByRole("button", { name: "\u00datil" }));
    expect(give).toHaveBeenCalledWith(ORG, ANSWER_ID, { rating: "up" });
    expect(await screen.findByRole("status")).toHaveTextContent("Obrigado");
  });

  it("asks why when not useful and shares nothing unless ticked", async () => {
    const give = vi.fn<GiveFeedback>().mockResolvedValue({ ok: true });
    render(<FeedbackBar organizationId={ORG} answer={answer} give={give} />);
    await userEvent.click(screen.getByRole("button", { name: "N\u00e3o \u00fatil" }));
    await userEvent.click(screen.getByRole("button", { name: "Incompleta" }));
    await userEvent.type(screen.getByLabelText(/Coment\u00e1rio/), "Faltam os feriados");
    await userEvent.click(screen.getByRole("button", { name: "Enviar" }));
    expect(give).toHaveBeenCalledWith(ORG, ANSWER_ID, {
      rating: "down",
      reason: "incomplete",
      comment: "Faltam os feriados",
      share: false,
    });
  });

  it("sends the question and the answer only when the person shares them", async () => {
    const give = vi.fn<GiveFeedback>().mockResolvedValue({ ok: true });
    render(<FeedbackBar organizationId={ORG} answer={answer} give={give} />);
    await userEvent.click(screen.getByRole("button", { name: "N\u00e3o \u00fatil" }));
    const box = screen.getByRole("checkbox", { name: /Partilhar a pergunta/ });
    expect(box).not.toBeChecked();
    await userEvent.click(box);
    await userEvent.click(screen.getByRole("button", { name: "Enviar" }));
    expect(give).toHaveBeenCalledWith(ORG, ANSWER_ID, expect.objectContaining({
      share: true,
      question: answer.question,
      answer: answer.answer,
    }));
  });

  it("says so when the answer is too old to rate", async () => {
    const give = vi.fn<GiveFeedback>().mockResolvedValue({ failure: "tooOld" });
    render(<FeedbackBar organizationId={ORG} answer={answer} give={give} />);
    await userEvent.click(screen.getByRole("button", { name: "\u00datil" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("j\u00e1 n\u00e3o pode ser avaliada");
  });

  it("offers only Copy when the answer was not counted", () => {
    render(<FeedbackBar organizationId={ORG} answer={{ ...answer, answer_id: null }} give={vi.fn()} />);
    expect(screen.queryByRole("button", { name: "\u00datil" })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Copiar" })).toBeInTheDocument();
  });
});
