import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

vi.mock("server-only", () => ({}));
vi.mock("@/lib/auth0", () => ({ auth0: { getAccessToken: vi.fn() } }));
vi.mock("next/navigation", () => ({ redirect: vi.fn() }));

import { composeEmail, sendEmail } from "@/app/(app)/assistente/actions";
import { EmailAction, type EmailTools, mailtoLink } from "@/components/assistant/EmailAction";
import type { EmailReview } from "@/lib/api-types";
import { auth0 } from "@/lib/auth0";

const ORG = "11111111-1111-4111-8111-111111111111";
const RITA = "33333333-3333-4333-8333-333333333333";

function proposal(draft: Record<string, unknown> = {}) {
  return {
    id: "44444444-4444-4444-8444-444444444444",
    kind: "send_email" as const,
    preview: "Enviar para ana@acme.test",
    expires_at: "2026-11-29T15:00:00Z",
    draft: {
      recipient: "ana@acme.test",
      recipients: ["ana@acme.test"],
      subject: "Quantos dias (29/11/2026)",
      body: "Tens 25 dias [1].",
      can_send: true,
      can_compose: true,
      ...draft,
    },
  };
}

function review(overrides: Partial<EmailReview> = {}): EmailReview {
  return {
    recipients: [{ address: "ana@acme.test", name: null, kind: "self", missing_sources: 0, data_allowed: true, blocked: null }],
    subject: "Reuni\u00e3o sobre f\u00e9rias",
    body: "Ol\u00e1 Rita, podemos falar na quinta?",
    unsupported_numbers: [],
    needs_external_ok: false,
    can_send: true,
    ...overrides,
  };
}

function tools(overrides: Partial<EmailTools> = {}): EmailTools {
  return {
    send: vi.fn().mockResolvedValue({ status: "done" }),
    compose: vi.fn().mockResolvedValue({ review: review() }),
    check: vi.fn().mockResolvedValue({ review: review() }),
    colleagues: vi.fn().mockResolvedValue([{ user_id: RITA, full_name: "Rita Sousa", role: "member" }]),
    ...overrides,
  };
}

const location = window.location;
beforeEach(() => {
  Object.defineProperty(window, "location", { configurable: true, value: { href: "" } });
});
afterEach(() => {
  Object.defineProperty(window, "location", { configurable: true, value: location });
  vi.unstubAllGlobals();
  vi.clearAllMocks();
});

describe("writing an e-mail from a checked answer", () => {
  it("sends nothing until a button is pressed, then sends the edits to the person", async () => {
    const used = tools();
    render(<EmailAction organizationId={ORG} action={proposal()} tools={used} />);
    await userEvent.click(screen.getByRole("button", { name: "Escrever e-mail" }));
    expect(screen.getByText("ana@acme.test (eu)")).toBeInTheDocument();
    const subject = screen.getByLabelText("Assunto");
    await userEvent.clear(subject);
    await userEvent.type(subject, "F\u00e9rias 2027");
    expect(used.send).not.toHaveBeenCalled();

    await userEvent.click(screen.getByRole("button", { name: "Enviar pelo EKA" }));
    expect(used.send).toHaveBeenCalledWith(ORG, proposal().id, "confirm", {
      subject: "F\u00e9rias 2027",
      body: "Tens 25 dias [1].",
      recipients: ["ana@acme.test"],
      via: "eka",
      externalOk: false,
    });
    expect(await screen.findByRole("status")).toHaveTextContent("vai para ana@acme.test");
  });

  it("without the platform's sending, opens the person's own e-mail program", async () => {
    const used = tools();
    render(<EmailAction organizationId={ORG} action={proposal({ can_send: false })} tools={used} />);
    await userEvent.click(screen.getByRole("button", { name: "Escrever e-mail" }));
    expect(screen.queryByRole("button", { name: "Enviar pelo EKA" })).not.toBeInTheDocument();
    expect(screen.getByText(/ainda n\u00e3o est\u00e1 ligado/)).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: "Abrir no meu e-mail" }));
    expect(vi.mocked(used.send).mock.calls[0]?.[3]?.via).toBe("mailto");
    expect(await screen.findByRole("status")).toHaveTextContent("Aberto no teu programa de e-mail");
    expect(window.location.href).toBe(
      `mailto:ana@acme.test?subject=${encodeURIComponent("Quantos dias (29/11/2026)")}&body=${encodeURIComponent("Tens 25 dias [1].")}`,
    );
  });

  it("has the agent write it for a colleague and shows what the platform found", async () => {
    const found = review({
      recipients: [
        review().recipients[0]!,
        { address: "rita@acme.test", name: "Rita Sousa", kind: "member", missing_sources: 1, data_allowed: true, blocked: "no_access" },
      ],
      unsupported_numbers: ["40000"],
    });
    const used = tools({ compose: vi.fn().mockResolvedValue({ review: found }), check: vi.fn().mockResolvedValue({ review: found }) });
    render(<EmailAction organizationId={ORG} action={proposal()} tools={used} />);
    await userEvent.click(screen.getByRole("button", { name: "Escrever e-mail" }));
    await userEvent.selectOptions(await screen.findByRole("combobox", { name: "Escolher colega" }), RITA);
    await userEvent.type(screen.getByLabelText("Para qu\u00ea?"), "marcar reuni\u00e3o");
    await userEvent.click(screen.getByRole("radio", { name: "Formal" }));
    await userEvent.click(screen.getByRole("button", { name: "Escrever com o agente" }));

    expect(used.compose).toHaveBeenCalledWith(ORG, proposal().id, {
      recipients: ["ana@acme.test", RITA],
      objective: "marcar reuni\u00e3o",
      tone: "formal",
    });
    expect(await screen.findByDisplayValue("Reuni\u00e3o sobre f\u00e9rias")).toBeInTheDocument();
    const checks = screen.getByRole("list", { name: "Antes de enviar" });
    expect(checks).toHaveTextContent("Rita Sousa: n\u00e3o pode abrir 1 fonte deste e-mail");
    expect(checks).toHaveTextContent("n\u00e3o est\u00e3o nas fontes: 40000");
    // The platform does not send to her; her own e-mail program still may.
    expect(screen.getByRole("button", { name: "Enviar pelo EKA" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Abrir no meu e-mail" })).toBeEnabled();
  });

  it("asks for a yes before anything goes outside the organization", async () => {
    const outside = review({
      recipients: [
        review().recipients[0]!,
        { address: "joana@parceiro.pt", name: null, kind: "external", missing_sources: 0, data_allowed: true, blocked: "domain_not_allowed" },
      ],
      needs_external_ok: true,
    });
    const used = tools({ check: vi.fn().mockResolvedValue({ review: outside }) });
    render(<EmailAction organizationId={ORG} action={proposal()} tools={used} />);
    await userEvent.click(screen.getByRole("button", { name: "Escrever e-mail" }));
    await userEvent.type(screen.getByRole("textbox", { name: "nome@empresa.pt" }), "Joana@Parceiro.pt{Enter}");
    expect(used.check).toHaveBeenCalledWith(ORG, proposal().id, expect.objectContaining({ recipients: ["ana@acme.test", "joana@parceiro.pt"] }));
    const open = await screen.findByRole("button", { name: "Abrir no meu e-mail" });
    await waitFor(() => expect(open).toBeDisabled());
    await userEvent.click(screen.getByRole("checkbox", { name: "Confirmo que este e-mail sai da organiza\u00e7\u00e3o." }));
    expect(open).toBeEnabled();
    await userEvent.click(open);
    expect(vi.mocked(used.send).mock.calls[0]?.[3]).toMatchObject({ via: "mailto", externalOk: true });
  });

  it("refuses an address that is not one, and more than three people", async () => {
    const used = tools();
    render(<EmailAction organizationId={ORG} action={proposal()} tools={used} />);
    await userEvent.click(screen.getByRole("button", { name: "Escrever e-mail" }));
    await userEvent.type(screen.getByRole("textbox", { name: "nome@empresa.pt" }), "sem arroba{Enter}");
    expect(await screen.findByRole("status")).toHaveTextContent("n\u00e3o parece v\u00e1lido");
    expect(used.check).not.toHaveBeenCalled();
  });

  it("puts a long message on the clipboard instead of the link", () => {
    const short = mailtoLink(["a@b.pt"], "S", "curto", "(cola)");
    expect(short.copied).toBe(false);
    const long = mailtoLink(["a@b.pt"], "S", "x".repeat(3000), "(cola)");
    expect(long).toEqual({ url: "mailto:a@b.pt?subject=S&body=(cola)", copied: true });
  });
});

describe("the e-mail server actions", () => {
  function backend(status: number, body: unknown = {}) {
    vi.mocked(auth0.getAccessToken).mockResolvedValue({ token: "t" } as never);
    const fetchMock = vi.fn().mockResolvedValue(new Response(JSON.stringify(body), { status }));
    vi.stubGlobal("fetch", fetchMock);
    return fetchMock;
  }
  const ACTION = proposal().id;

  it("sends what the person chose, and reports a refusal", async () => {
    const fetchMock = backend(200, { status: "done" });
    await sendEmail(ORG, ACTION, "confirm", { subject: "S", body: "B", recipients: ["a@b.pt"], via: "eka", externalOk: true });
    expect(JSON.parse(String((fetchMock.mock.calls[0]?.[1] as RequestInit).body))).toEqual({
      subject: "S",
      body: "B",
      recipients: ["a@b.pt"],
      via: "eka",
      external_ok: true,
    });
    backend(400, { detail: "no" });
    expect(await sendEmail(ORG, ACTION, "confirm", { subject: "S", body: "B", recipients: ["a@b.pt"], via: "eka", externalOk: false })).toEqual({
      failure: "refused",
    });
  });

  it("asks the agent only for a well-formed request", async () => {
    const fetchMock = backend(200, review());
    expect(await composeEmail(ORG, ACTION, { recipients: ["a@b.pt", "c@d.pt", "e@f.pt", "g@h.pt"] })).toEqual({ failure: "invalid" });
    expect(await composeEmail("x", ACTION, { recipients: ["a@b.pt"] })).toEqual({ failure: "invalid" });
    expect(fetchMock).not.toHaveBeenCalled();
    expect(await composeEmail(ORG, ACTION, { recipients: ["a@b.pt"], tone: "rude" as never })).toEqual({ review: review() });
    expect(JSON.parse(String((fetchMock.mock.calls[0]?.[1] as RequestInit).body)).tone).toBe("neutral");
    backend(400, { detail: "this e-mail can no longer be changed; ask again" });
    expect(await composeEmail(ORG, ACTION, { recipients: ["a@b.pt"] })).toEqual({ failure: "expired" });
  });
});
