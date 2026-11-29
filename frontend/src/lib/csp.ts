// The Content Security Policy of one page view (Phase 10d). Scripts run only
// when they carry this view's nonce, or when such a script loaded them
// ('strict-dynamic'): a script injected into the page has no nonce and the
// browser refuses it. Next.js reads the nonce from the request's policy and
// puts it on its own scripts, so every page is rendered per request.

type Options = {
  // Development needs eval for React's error overlay and a websocket for
  // reloading; production gets neither.
  dev?: boolean;
  // Sites a form may lead to after the app itself (sign in, Google Drive).
  formTargets?: string[];
};

export function contentSecurityPolicy(nonce: string, { dev = false, formTargets = [] }: Options = {}): string {
  const directives = [
    "default-src 'self'",
    `script-src 'self' 'nonce-${nonce}' 'strict-dynamic'${dev ? " 'unsafe-eval'" : ""}`,
    // React and the UI library write style attributes; styles cannot run code.
    "style-src 'self' 'unsafe-inline'",
    // Profile pictures come from the sign-in provider (Google, Gravatar).
    "img-src 'self' data: blob: https:",
    "font-src 'self' data:",
    `connect-src 'self'${dev ? " ws:" : ""}`,
    "object-src 'none'",
    "base-uri 'self'",
    ["form-action 'self'", ...formTargets].join(" "),
    "frame-ancestors 'none'",
  ];
  if (!dev) directives.push("upgrade-insecure-requests");
  return directives.join("; ");
}

// 128 random bits, new for every request.
export function newNonce(): string {
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  return btoa(String.fromCharCode(...bytes));
}
