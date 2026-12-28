import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

/**
 * keycloak-js refuses a second `init()` on its instance. The provider can
 * mount twice in one page load (antd's motion switch under reduced motion
 * remounts everything beneath it, found at the site 2026-12-01), so the
 * second mount must reuse the first init, never call it again.
 */

const init = vi.fn(async () => {
  if (init.mock.calls.length > 1)
    throw new Error("A 'Keycloak' instance can only be initialized once.");
  return true;
});

vi.mock("keycloak-js", () => ({
  default: class {
    token = "access";
    tokenParsed = { exp: 2_000 };
    refreshTokenParsed = { exp: 3_000 };
    init = init;
    updateToken = vi.fn(async () => true);
  },
}));
vi.mock("../auth/config", () => ({
  AUTH_MODE: "oidc",
  API_BASE_URL: "http://api.test",
  KEYCLOAK_URL: "http://kc.test",
  KEYCLOAK_REALM: "dw",
  KEYCLOAK_CLIENT_ID: "dw-web",
}));

beforeEach(() => {
  vi.resetModules();
  init.mockClear();
  vi.stubGlobal(
    "fetch",
    vi.fn(
      async () =>
        new Response(
          JSON.stringify({
            principal_id: "p",
            subject: "s",
            email: null,
            display_name: "Lan",
            memberships: [],
            is_platform_operator: true,
          }),
          { status: 200 },
        ),
    ),
  );
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("Keycloak is initialised once per page load", () => {
  it("answers a second ask with the first init", async () => {
    const { initKeycloak } = await import("../auth/keycloak");
    const first = initKeycloak({ onLoad: "login-required" });
    const second = initKeycloak({ onLoad: "login-required" });
    expect(second).toBe(first);
    await expect(second).resolves.toBe(true);
    expect(init).toHaveBeenCalledTimes(1);
  });

  it("signs in when the provider mounts a second time in the same load", async () => {
    const { AuthProvider, useAuth } = await import("../auth/auth-context");
    function Probe() {
      return <p>{useAuth().status}</p>;
    }
    const tree = (
      <AuthProvider>
        <Probe />
      </AuthProvider>
    );
    render(tree);
    await screen.findByText("ready");
    cleanup();
    render(tree);
    expect(await screen.findByText("ready")).toBeTruthy();
    expect(init).toHaveBeenCalledTimes(1);
  });
});
