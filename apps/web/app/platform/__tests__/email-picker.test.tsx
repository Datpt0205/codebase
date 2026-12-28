import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { UiProvider } from "@dw/ui";

// The accounts an email box offers: every one of them, and
// the ones made since the page loaded.

vi.mock("../../../lib/auth/auth-context", () => ({
  useAuth: () => ({
    isPlatformOperator: true,
    principalId: "u-0",
    roles: [],
    hasScope: () => true,
    hasRole: () => false,
    active: { workspaceId: "w-1" },
  }),
}));
vi.mock("next/navigation", () => ({
  useSearchParams: () => new URLSearchParams("tab=operators"),
  usePathname: () => "/platform",
  useRouter: () => ({ replace: vi.fn(), push: vi.fn() }),
}));
vi.mock("../../../components/platform/support-console", () => ({
  SupportConsole: () => null,
}));
const people = vi.hoisted(() => ({ count: 11, fails: false }));
const api: Record<string, () => Promise<unknown>> = {
  listPlatformUsers: async () => {
    if (people.fails) throw new Error("offline");
    return Array.from({ length: people.count }, (_, index) => ({
      user_id: `u-${index + 1}`,
      email: `nguoi${String(index + 1).padStart(2, "0")}@congty.vn`,
      display_name: `Người ${String(index + 1).padStart(2, "0")}`,
    }));
  },
};
vi.mock("../../../lib/session", () => ({
  apiClient: () =>
    new Proxy({}, { get: (_, name: string) => api[name] ?? (async () => []) }),
}));

import PlatformPage from "../page";

afterEach(() => {
  cleanup();
  people.count = 11;
  people.fails = false;
});

async function openBox() {
  render(
    <UiProvider>
      <PlatformPage />
    </UiProvider>,
  );
  const box = await screen.findByRole<HTMLInputElement>("combobox", {
    name: "Email",
  });
  // What was read as the page loaded is in the list.
  await new Promise((done) => setTimeout(done, 50));
  return box;
}

/** Opens the list and takes its last account with the keyboard: antd draws
 * only the rows in view, so the last is not in jsdom's page. */
async function takeLast(box: HTMLInputElement) {
  fireEvent.focus(box);
  fireEvent.mouseDown(box);
  await screen.findByText("Người 01");
  await new Promise((done) => setTimeout(done, 50));
  // Onto the first, then back over the top to the last.
  fireEvent.keyDown(box, { key: "ArrowDown", which: 40, keyCode: 40 });
  fireEvent.keyDown(box, { key: "ArrowUp", which: 38, keyCode: 38 });
  fireEvent.keyDown(box, { key: "Enter", which: 13, keyCode: 13 });
  return box.value;
}

it("offers the last of twelve by name without a letter typed, though made after the page loaded", async () => {
  const box = await openBox();
  people.count = 12;
  expect(await takeLast(box)).toBe("nguoi12@congty.vn");
}, 20_000);

it("keeps the accounts it had when reading them again fails", async () => {
  const box = await openBox();
  people.fails = true;
  expect(await takeLast(box)).toBe("nguoi11@congty.vn");
}, 20_000);
