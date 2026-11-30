import { render, screen } from "@testing-library/react";
import { readFileSync } from "node:fs";

import { PrivacyText } from "@/components/privacy/PrivacyText";
import { en } from "@/i18n/en";
import { fr } from "@/i18n/fr";
import { ptPT } from "@/i18n/pt-PT";
import { DATA_CONTROLLER, PRIVACY_CONTACT } from "@/lib/privacy";

describe("the privacy page", () => {
  it("names who is responsible and how to reach them", () => {
    render(<PrivacyText t={ptPT.privacy} />);
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent(ptPT.privacy.title);
    expect(screen.getByText(new RegExp(DATA_CONTROLLER.replace(/[()]/g, "\\$&")))).toBeInTheDocument();
    expect(screen.getByRole("link", { name: PRIVACY_CONTACT })).toHaveAttribute("href", `mailto:${PRIVACY_CONTACT}`);
  });

  it("lists every service that sees personal data, in every language", () => {
    for (const t of [ptPT, en, fr]) {
      const text = t.privacy.sections.flatMap((section) => section.items).join(" ");
      for (const name of ["Oracle", "Auth0", "Mistral", "Google Drive", "Checkly", "Brevo"]) expect(text).toContain(name);
      expect(t.privacy.sections).toHaveLength(ptPT.privacy.sections.length);
    }
  });

  it("opens without a session and is linked from the entry page and the account menu", () => {
    const proxy = readFileSync("src/proxy.ts", "utf8");
    expect(proxy).toContain('const PRIVACY_PAGE = "/privacidade"');
    expect(proxy).toContain("pathname === PRIVACY_PAGE");
    expect(readFileSync("src/app/page.tsx", "utf8")).toContain('href="/privacidade"');
    // On the entry page it says what it opens, not just a word.
    expect(readFileSync("src/app/page.tsx", "utf8")).toContain("{all.privacy.title}");
    expect(readFileSync("src/components/shell/AccountMenu.tsx", "utf8")).toContain('href="/privacidade"');
  });
});
