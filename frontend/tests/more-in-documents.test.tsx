import { render, screen } from "@testing-library/react";

import { DocumentPageView } from "@/components/documents/DocumentPageView";
import { MoreInDocuments, relatedSections } from "@/components/assistant/MoreInDocuments";
import type { Answer, AnswerSource, DocumentPage } from "@/lib/api-types";

const ORG = "11111111-1111-4111-8111-111111111111";
const DOC = "22222222-2222-4222-8222-222222222222";
const OTHER = "33333333-3333-4333-8333-333333333333";

const source = (number: number, cited: boolean, heading: string | null, document_id = DOC): AnswerSource => ({
  number,
  cited,
  chunk_id: `4444444${number}-4444-4444-8444-444444444444`,
  document_id,
  version_id: "v",
  title: document_id === DOC ? "manual-ferias.txt" : "politica-compras.txt",
  heading,
  snippet: "texto",
  start_char: 0,
  end_char: 5,
});

const answer: Answer = {
  question: "Quantos dias de ferias tenho?",
  answer: "Tens 25 dias [1].",
  abstained: false,
  verified: true,
  sources: [
    source(1, true, "1. Ferias"),
    source(2, false, "1. Ferias"),
    source(3, false, "2. Transicao de ferias para o ano seguinte"),
    source(4, false, "4. Trabalho a tempo parcial"),
    source(5, false, "3. Compras", OTHER),
    source(6, false, null),
  ],
  prompt_id: "p",
  model: null,
  note: null,
  timings_ms: {},
};

describe("Mais nos documentos citados (AL52)", () => {
  it("lists the other sections of the cited documents only, once each", () => {
    expect(relatedSections(answer).map((s) => s.heading)).toEqual([
      "2. Transicao de ferias para o ano seguinte",
      "4. Trabalho a tempo parcial",
    ]);
    expect(relatedSections({ ...answer, abstained: true })).toEqual([]);
  });

  it("opens the document at that section", () => {
    render(<MoreInDocuments organizationId={ORG} answer={answer} />);
    expect(screen.getByRole("link", { name: /Trabalho a tempo parcial/ })).toHaveAttribute(
      "href",
      `/documentos/${DOC}?org=${ORG}&passage=44444444-4444-4444-8444-444444444444`,
    );
  });

  it("shows nothing when there is no other section", () => {
    const { container } = render(
      <MoreInDocuments organizationId={ORG} answer={{ ...answer, sources: [source(1, true, "1. Ferias")] }} />,
    );
    expect(container).toBeEmptyDOMElement();
  });

  it("marks the chosen section on the document page and offers the start", () => {
    const page = {
      document: { id: DOC, title: "manual-ferias.txt" },
      read_at: null,
      passages: 5,
      excerpt: [
        { heading: "4. Trabalho a tempo parcial", content: "Quem trabalha a tempo parcial tem 25 dias.", focus: true },
        { heading: null, content: "Seguinte.", focus: false },
      ],
      failure: null,
    } as unknown as DocumentPage;
    render(<DocumentPageView organizationId={ORG} page={page} />);
    expect(screen.getByText("Quem trabalha a tempo parcial tem 25 dias.").closest("li")).toHaveAttribute("aria-current", "true");
    expect(screen.getByRole("link", { name: "Ver do in\u00edcio" })).toHaveAttribute("href", `/documentos/${DOC}?org=${ORG}`);
  });
});
