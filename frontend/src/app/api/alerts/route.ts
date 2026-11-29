import { NextResponse } from "next/server";

import { backendFetch, SignedOutError } from "@/lib/backend";

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

// The alerts bell asks here, every minute. A route handler, not a server
// action: a server action that refreshes the session cookie makes Next.js
// render the page again, and the bell would ask again, without end.
async function forward(path: string, init?: RequestInit) {
  try {
    const response = await backendFetch(path, init);
    if (response.status === 204) return new NextResponse(null, { status: 204 });
    const data = await response.json().catch(() => ({}));
    return NextResponse.json(data, { status: response.status });
  } catch (error) {
    if (error instanceof SignedOutError) return NextResponse.json({ detail: "signed out" }, { status: 401 });
    return NextResponse.json({ detail: "backend unreachable" }, { status: 502 });
  }
}

/** The person's alerts in one organization: what happened, never the answer. */
export async function GET(request: Request) {
  const organizationId = new URL(request.url).searchParams.get("org") ?? "";
  if (!UUID.test(organizationId)) return NextResponse.json({ detail: "invalid organization" }, { status: 400 });
  return forward(`/organizations/${organizationId}/alerts/`);
}

/** Marks the person's alerts in one organization as read. */
export async function POST(request: Request) {
  const body = (await request.json().catch(() => ({}))) as { organizationId?: unknown };
  const organizationId = typeof body.organizationId === "string" ? body.organizationId : "";
  if (!UUID.test(organizationId)) return NextResponse.json({ detail: "invalid organization" }, { status: 400 });
  return forward(`/organizations/${organizationId}/alerts/read`, { method: "POST" });
}
