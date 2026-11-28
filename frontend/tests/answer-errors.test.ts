// @vitest-environment node
import { errorKindFromStatus } from "@/lib/api-types";
import { en } from "@/i18n/en";
import { fr } from "@/i18n/fr";
import { ptPT as pt } from "@/i18n/pt-PT";

describe("an answer that could not be given", () => {
  it("tells the person's own question limit apart from the other failures", () => {
    expect(errorKindFromStatus(429)).toBe("tooMany");
    expect(errorKindFromStatus(503)).toBe("unavailable");
    expect(errorKindFromStatus(500)).toBe("unknown");
  });

  it("explains the limit in every language", () => {
    for (const t of [pt, en, fr]) expect(t.assistant.errors.tooMany).toMatch(/20/);
  });
});
