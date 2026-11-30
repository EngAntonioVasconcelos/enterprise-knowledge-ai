import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { FollowUps, onSubject } from "@/components/assistant/FollowUps";
import type { Answer } from "@/lib/api-types";

const ORG = "11111111-1111-4111-8111-111111111111";
const answer: Answer = {
  question: "Quantos dias de ferias tenho?",
  answer: "Tens 25 dias [1].",
  abstained: false,
  verified: true,
  sources: [
    { number: 1, cited: true, chunk_id: "c1", document_id: "d", version_id: "v", title: "Manual", heading: null, snippet: "Cada colaborador tem 25 dias.", start_char: 0, end_char: 9 },
  ],
  prompt_id: "p",
  model: null,
  note: null,
  timings_ms: {},
  language: "pt",
};

describe("Continuar com (AL52)", () => {
  it("sends only the passages of the documents the answer cites", () => {
    const base = answer.sources[0]!;
    const sources = [
      base,
      { ...base, number: 2, cited: false, snippet: "Tempo parcial: 25 dias." },
      { ...base, number: 3, cited: false, document_id: "other", snippet: "Compras: 3 orcamentos." },
    ];
    expect(onSubject({ ...answer, sources })).toEqual(["Cada colaborador tem 25 dias.", "Tempo parcial: 25 dias."]);
    expect(onSubject({ ...answer, sources: [] })).toEqual([]);
  });

  it("asks for suggestions from the question and the answer, and asks the chosen one", async () => {
    const suggest = vi.fn().mockResolvedValue(["E para os estagiarios?", "Posso passar dias para o ano seguinte?"]);
    const onAsk = vi.fn();
    render(<FollowUps organizationId={ORG} answer={answer} suggest={suggest} onAsk={onAsk} />);
    expect(suggest).toHaveBeenCalledWith(ORG, answer.question, answer.answer, "pt", ["Cada colaborador tem 25 dias."]);
    await userEvent.click(await screen.findByRole("button", { name: "E para os estagiarios?" }));
    expect(onAsk).toHaveBeenCalledWith("E para os estagiarios?");
    expect(screen.getByText("Continuar com")).toBeInTheDocument();
  });

  it("shows nothing when there are no suggestions", async () => {
    const suggest = vi.fn().mockResolvedValue([]);
    const { container } = render(<FollowUps organizationId={ORG} answer={answer} suggest={suggest} onAsk={vi.fn()} />);
    await screen.findByText("Continuar com").catch(() => null);
    await vi.waitFor(() => expect(container).toBeEmptyDOMElement());
  });
});
