import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

/**
 * The first-setup page opens without signing in, and it is the only page that
 * does: AuthProvider starts Keycloak's `login-required` sign-in on every
 * other path, a near miss of /setup included.
 */

const init = vi.fn(async () => true);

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
          }),
          { status: 200 },
        ),
    ),
  );
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  window.history.pushState({}, "", "/");
});

async function renderAt(path: string) {
  window.history.pushState({}, "", path);
  const { AuthProvider, useAuth } = await import("../auth/auth-context");
  function Probe() {
    return <p>{useAuth().status}</p>;
  }
  render(
    <AuthProvider>
      <Probe />
    </AuthProvider>,
  );
}

describe("which pages start the sign-in", () => {
  it("does not start it on /setup", async () => {
    await renderAt("/setup");
    expect(await screen.findByText("unauthenticated")).toBeTruthy();
    expect(init).not.toHaveBeenCalled();
  });

  it.each(["/", "/platform", "/setup/x", "/setupx", "/dev-login"])(
    "starts the login-required sign-in on %s",
    async (path) => {
      await renderAt(path);
      await screen.findByText("no-workspace");
      expect(init).toHaveBeenCalledTimes(1);
      expect(init).toHaveBeenCalledWith(
        expect.objectContaining({ onLoad: "login-required" }),
      );
    },
  );
});
