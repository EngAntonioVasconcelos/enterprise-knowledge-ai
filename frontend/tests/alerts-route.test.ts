vi.mock("server-only", () => ({}));
vi.mock("@/lib/auth0", () => ({ auth0: { getAccessToken: vi.fn() } }));

import { GET, POST } from "@/app/api/alerts/route";
import { auth0 } from "@/lib/auth0";

const ORG = "11111111-1111-4111-8111-111111111111";

beforeEach(() => vi.stubEnv("EKA_API_URL", "http://backend.test:8000"));

afterEach(() => {
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
});

describe("/api/alerts", () => {
  it("reads the person's alerts with their token", async () => {
    vi.mocked(auth0.getAccessToken).mockResolvedValue({ token: "secret-token" } as never);
    const backend = vi.fn().mockResolvedValue(new Response(JSON.stringify({ alerts: [], unread: 0 }), { status: 200 }));
    vi.stubGlobal("fetch", backend);

    const response = await GET(new Request(`http://localhost/api/alerts?org=${ORG}`));

    expect(response.status).toBe(200);
    expect(await response.json()).toEqual({ alerts: [], unread: 0 });
    const [url, init] = backend.mock.calls[0] as [string, RequestInit];
    expect(url).toBe(`http://backend.test:8000/api/v1/organizations/${ORG}/alerts/`);
    expect(new Headers(init.headers).get("Authorization")).toBe("Bearer secret-token");
  });

  it("marks them read", async () => {
    vi.mocked(auth0.getAccessToken).mockResolvedValue({ token: "t" } as never);
    const backend = vi.fn().mockResolvedValue(new Response(null, { status: 204 }));
    vi.stubGlobal("fetch", backend);

    const response = await POST(
      new Request("http://localhost/api/alerts", { method: "POST", body: JSON.stringify({ organizationId: ORG }) }),
    );

    expect(response.status).toBe(204);
    const [url, init] = backend.mock.calls[0] as [string, RequestInit];
    expect(url).toBe(`http://backend.test:8000/api/v1/organizations/${ORG}/alerts/read`);
    expect(init.method).toBe("POST");
  });

  it("refuses a bad organization before calling the backend", async () => {
    const backend = vi.fn();
    vi.stubGlobal("fetch", backend);
    expect((await GET(new Request("http://localhost/api/alerts?org=nope"))).status).toBe(400);
    expect((await POST(new Request("http://localhost/api/alerts", { method: "POST", body: "{}" }))).status).toBe(400);
    expect(backend).not.toHaveBeenCalled();
  });
});
