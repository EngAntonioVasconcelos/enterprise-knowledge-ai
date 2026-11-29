import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

vi.mock("server-only", () => ({}));
vi.mock("@/lib/auth0", () => ({ auth0: { getAccessToken: vi.fn() } }));
vi.mock("next/navigation", () => ({ redirect: vi.fn() }));

import { decideAction } from "@/app/(app)/assistente/actions";
import { EmailAction } from "@/components/assistant/EmailAction";
import { ReportAction } from "@/components/assistant/ReportAction";
import { auth0 } from "@/lib/auth0";

const ORG = "11111111-1111-4111-8111-111111111111";
const ACTION = {
  id: "22222222-2222-4222-8222-222222222222",
  kind: "save_report" as const,
  preview: "Guardar como relat\u00f3rio privado \u00abQuantos dias (29/11/2026)\u00bb, com 1 fonte. S\u00f3 tu o v\u00eas.",
  expires_at: "2026-11-29T12:00:00Z",
};

function backend(status: number, body: unknown = {}) {
  vi.mocked(auth0.getAccessToken).mockResolvedValue({ token: "t" } as never);
  const fetchMock = vi.fn().mockResolvedValue(new Response(JSON.stringify(body), { status }));
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

afterEach(() => {
  vi.unstubAllGlobals();
  vi.clearAllMocks();
});

describe("saving an answer as a report", () => {
  it("saves nothing until the person presses Save, then says where it is", async () => {
    const fetchMock = backend(200, { status: "done", error: null });
    render(<ReportAction organizationId={ORG} action={ACTION} decide={decideAction} />);
    expect(screen.getByText(ACTION.preview)).toBeInTheDocument();
    expect(screen.getByText("Nada \u00e9 guardado sem a tua confirma\u00e7\u00e3o.")).toBeInTheDocument();
    expect(fetchMock).not.toHaveBeenCalled();

    await userEvent.click(screen.getByRole("button", { name: "Guardar" }));
    expect(await screen.findByRole("status")).toHaveTextContent("Relat\u00f3rio guardado. S\u00f3 tu o v\u00eas.");
    expect(screen.getByRole("link", { name: "Ver em Documentos" })).toHaveAttribute("href", "/documentos");
    expect(String(fetchMock.mock.calls[0]?.[0])).toContain(`/organizations/${ORG}/actions/${ACTION.id}/confirm`);
    expect(fetchMock.mock.calls[0]?.[1]?.method).toBe("POST");
  });

  it("lets the person say no", async () => {
    const fetchMock = backend(200, { status: "cancelled" });
    render(<ReportAction organizationId={ORG} action={ACTION} decide={decideAction} />);
    await userEvent.click(screen.getByRole("button", { name: "Agora n\u00e3o" }));
    expect(await screen.findByRole("status")).toHaveTextContent("N\u00e3o foi guardado.");
    expect(String(fetchMock.mock.calls[0]?.[0])).toContain("/cancel");
  });

  it("explains an expired offer and the daily limit", async () => {
    backend(200, { status: "expired" });
    const { unmount } = render(<ReportAction organizationId={ORG} action={ACTION} decide={decideAction} />);
    await userEvent.click(screen.getByRole("button", { name: "Guardar" }));
    expect(await screen.findByRole("status")).toHaveTextContent("Esta proposta expirou.");
    unmount();

    backend(429);
    render(<ReportAction organizationId={ORG} action={ACTION} decide={decideAction} />);
    await userEvent.click(screen.getByRole("button", { name: "Guardar" }));
    expect(await screen.findByRole("status")).toHaveTextContent("o m\u00e1ximo de relat\u00f3rios de hoje");
  });

  it("asks the backend only for a well-formed action and decision", async () => {
    const fetchMock = backend(200, { status: "done" });
    expect(await decideAction("not-an-id", ACTION.id, "confirm")).toEqual({ failure: "unavailable" });
    expect(await decideAction(ORG, ACTION.id, "delete" as never)).toEqual({ failure: "unavailable" });
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("sends an e-mail only to the person's own address, with their edits, after Send", async () => {
    const send = vi.fn().mockResolvedValue({ status: "done" });
    const action = {
      id: "44444444-4444-4444-8444-444444444444",
      kind: "email_me" as const,
      preview: "Enviar para ana@acme.test",
      expires_at: "2026-11-29T15:00:00Z",
      draft: { recipient: "ana@acme.test", subject: "Quantos dias (29/11/2026)", body: "Tens 25 dias [1]." },
    };
    render(<EmailAction organizationId={ORG} action={action} send={send} />);
    await userEvent.click(screen.getByRole("button", { name: "Enviar-me por e-mail" }));
    expect(screen.getByText("ana@acme.test")).toBeInTheDocument();
    // The address is shown, never a field.
    expect(screen.queryByDisplayValue("ana@acme.test")).not.toBeInTheDocument();
    const subject = screen.getByLabelText("Assunto");
    await userEvent.clear(subject);
    await userEvent.type(subject, "F\u00e9rias 2027");
    expect(send).not.toHaveBeenCalled();

    await userEvent.click(screen.getByRole("button", { name: "Enviar" }));
    expect(send).toHaveBeenCalledWith(ORG, action.id, "confirm", { subject: "F\u00e9rias 2027", body: "Tens 25 dias [1]." });
    expect(await screen.findByRole("status")).toHaveTextContent("vai para ana@acme.test");
  });

  it("sends the edits to the backend, and never a recipient", async () => {
    const fetchMock = backend(200, { status: "done" });
    await decideAction(ORG, ACTION.id, "confirm", { subject: "S", body: "B" });
    const init = fetchMock.mock.calls[0]?.[1] as RequestInit;
    expect(JSON.parse(String(init.body))).toEqual({ subject: "S", body: "B" });
  });
});
