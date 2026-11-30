import { render, screen } from "@testing-library/react";

import { GuideText } from "@/components/guide/GuideText";
import { ptPT } from "@/i18n/pt-PT";
import { askHref, GUIDE_QUESTIONS } from "@/lib/guide";

describe("testing guide (C4, C5)", () => {
  it("lists ten questions that open the assistant with the question asked", () => {
    render(<GuideText t={ptPT.guide} privacyTitle={ptPT.guide.privacyLink} />);
    expect(GUIDE_QUESTIONS).toHaveLength(10);
    const first = GUIDE_QUESTIONS[0]!.question;
    expect(screen.getByRole("link", { name: first })).toHaveAttribute("href", askHref(first));
    expect(askHref("a b?")).toBe("/assistente?q=a%20b%3F");
  });

  it("explains the permissions question and shows the conditions with the privacy link", () => {
    render(<GuideText t={ptPT.guide} privacyTitle={ptPT.guide.privacyLink} />);
    expect(screen.getByText(/documento confidencial que s\u00f3 os administradores/)).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Condi\u00e7\u00f5es do teste" }).closest("section")).toHaveAttribute("id", "condicoes");
    expect(screen.getByRole("link", { name: "Como tratamos os teus dados" })).toHaveAttribute("href", "/privacidade");
  });

  it("opens without a session and is linked from the invitation, the assistant and the account menu", async () => {
    const { readFileSync } = await import("node:fs");
    const proxy = readFileSync("src/proxy.ts", "utf8");
    expect(proxy).toContain('const GUIDE_PAGE = "/guia"');
    expect(proxy).toContain("pathname === GUIDE_PAGE");
    expect(readFileSync("src/components/invitations/AcceptInvitation.tsx", "utf8")).toContain('href="/guia#condicoes"');
    expect(readFileSync("src/components/assistant/AssistantView.tsx", "utf8")).toContain('href="/guia"');
    expect(readFileSync("src/components/shell/AccountMenu.tsx", "utf8")).toContain('href="/guia"');
  });
});
