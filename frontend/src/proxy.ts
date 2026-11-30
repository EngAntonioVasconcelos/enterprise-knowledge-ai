import { NextResponse, type NextRequest } from "next/server";

import { auth0 } from "@/lib/auth0";
import { contentSecurityPolicy, newNonce } from "@/lib/csp";
import { publicUrl } from "@/lib/public-url";

const INVITATION_PAGE = "/invitations/accept";
// The privacy notice is for anyone, before or after signing in.
const PRIVACY_PAGE = "/privacidade";
// The testing guide and its conditions (C4, C5): linked from the invitation.
const GUIDE_PAGE = "/guia";

function policy(): string {
  const formTargets = ["https://accounts.google.com"];
  if (process.env.AUTH0_DOMAIN) formTargets.push(`https://${process.env.AUTH0_DOMAIN}`);
  return contentSecurityPolicy(newNonce(), { dev: process.env.NODE_ENV === "development", formTargets });
}

// Auth0 lets most requests through and may refresh the session cookie on
// the way. The page then needs the policy on the request too: Next.js reads
// the nonce from it and puts it on the page's scripts.
function withPolicy(request: NextRequest, auth: NextResponse, csp: string): NextResponse {
  if (!auth.headers.has("x-middleware-next")) {
    // A redirect or an answer of Auth0 itself (/auth/*): no page to render.
    auth.headers.set("Content-Security-Policy", csp);
    return auth;
  }
  const headers = new Headers(request.headers);
  headers.set("content-security-policy", csp);
  const response = NextResponse.next({ request: { headers } });
  auth.headers.forEach((value, key) => {
    if (!key.startsWith("x-middleware-") && key !== "set-cookie") response.headers.set(key, value);
  });
  for (const cookie of auth.cookies.getAll()) response.cookies.set(cookie);
  response.headers.set("Content-Security-Policy", csp);
  return response;
}

// Every request passes here: Auth0 handles /auth/* (sign in, callback, sign
// out) and keeps the session fresh; pages of the app need a session.
export async function proxy(request: NextRequest) {
  const csp = policy();
  const response = withPolicy(request, await auth0.middleware(request), csp);
  const { pathname } = request.nextUrl;
  // The invitation page opens before signing in: it keeps the token and
  // then sends the person to sign in.
  if (pathname.startsWith("/auth") || pathname === "/" || pathname === INVITATION_PAGE || pathname === PRIVACY_PAGE || pathname === GUIDE_PAGE) return response;

  const session = await auth0.getSession(request);
  if (!session) {
    if (pathname.startsWith("/api/")) {
      return NextResponse.json({ detail: "signed out" }, { status: 401 });
    }
    return NextResponse.redirect(publicUrl("/", request.url));
  }
  return response;
}

export const config = {
  // /health is for the uptime monitor: it never needs a session.
  matcher: ["/((?!_next/static|_next/image|favicon.ico|sitemap.xml|robots.txt|health$).*)"],
};
