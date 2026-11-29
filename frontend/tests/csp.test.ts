import { readFileSync } from "node:fs";

import { contentSecurityPolicy, newNonce } from "@/lib/csp";

const directive = (policy: string, name: string) =>
  policy.split("; ").find((part) => part.startsWith(`${name} `)) ?? "";

describe("the content security policy", () => {
  it("runs only scripts with this request's nonce, never inline ones", () => {
    const policy = contentSecurityPolicy("abc123");
    const scripts = directive(policy, "script-src");
    expect(scripts).toContain("'nonce-abc123'");
    expect(scripts).toContain("'strict-dynamic'");
    expect(scripts).not.toContain("unsafe-inline");
    expect(scripts).not.toContain("unsafe-eval");
  });

  it("closes plugins, framing, base changes and plain http in production", () => {
    const policy = contentSecurityPolicy("n");
    expect(directive(policy, "object-src")).toBe("object-src 'none'");
    expect(directive(policy, "frame-ancestors")).toBe("frame-ancestors 'none'");
    expect(directive(policy, "base-uri")).toBe("base-uri 'self'");
    expect(policy).toContain("upgrade-insecure-requests");
    expect(directive(policy, "connect-src")).toBe("connect-src 'self'");
  });

  it("lets forms lead only to the app and the sign-in sites given", () => {
    const policy = contentSecurityPolicy("n", { formTargets: ["https://accounts.google.com"] });
    expect(directive(policy, "form-action")).toBe("form-action 'self' https://accounts.google.com");
  });

  it("allows what development reloading needs only in development", () => {
    const policy = contentSecurityPolicy("n", { dev: true });
    expect(directive(policy, "script-src")).toContain("'unsafe-eval'");
    expect(directive(policy, "connect-src")).toBe("connect-src 'self' ws:");
    expect(policy).not.toContain("upgrade-insecure-requests");
  });

  it("makes a new random nonce for every request", () => {
    const first = newNonce();
    expect(first).toMatch(/^[A-Za-z0-9+/]{22}==$/);
    expect(newNonce()).not.toBe(first);
  });

  it("is sent on the page request, where Next.js reads the nonce", () => {
    const proxy = readFileSync("src/proxy.ts", "utf8");
    expect(proxy).toContain('headers.set("content-security-policy", csp)');
    expect(proxy).toContain('response.headers.set("Content-Security-Policy", csp)');
  });
});
