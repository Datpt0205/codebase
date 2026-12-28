import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { Integration } from "@dw/contracts";
import { UiProvider } from "@dw/ui";

const listIntegrations = vi.fn(async (): Promise<Integration[]> => []);
vi.mock("../../../lib/session", () => ({
  apiClient: () => ({ listIntegrations }),
}));

import IntegrationsPage from "../page";

const tool = (over: Partial<Integration>): Integration => ({
  tool: "sales.lead_time",
  version: "1.0.0",
  description: "Đọc thời gian giao hàng của một mã.",
  side_effect_level: "none",
  approval_policy: "never",
  requires_approval: false,
  idempotent: true,
  timeout_seconds: 10,
  required_scopes: ["sales.case.read"],
  ...over,
});

const show = () =>
  render(
    <UiProvider>
      <IntegrationsPage />
    </UiProvider>,
  );

afterEach(cleanup);

describe("Tích hợp và kết nối", () => {
  it("lists every tool of the agents with what it touches and when a person decides", async () => {
    listIntegrations.mockResolvedValueOnce([
      tool({}),
      tool({
        tool: "demo.notes",
        side_effect_level: "internal",
        approval_policy: "conditional",
      }),
      tool({
        tool: "demo.mail",
        version: "2.1.0",
        side_effect_level: "external",
        approval_policy: "always",
      }),
      tool({
        tool: "demo.pay",
        side_effect_level: "critical",
        approval_policy: "always",
        idempotent: false,
      }),
    ]);
    show();
    for (const [name, touches, decides] of [
      ["sales.lead_time", "Không ghi gì", "Không cần duyệt"],
      ["demo.notes", "Ghi trong hệ thống", "Duyệt khi có điều kiện"],
      ["demo.mail", "Ra ngoài hệ thống", "Luôn cần duyệt"],
      ["demo.pay", "Nghiêm trọng", "Luôn cần duyệt"],
    ] as const) {
      const card = (await screen.findByText(name)).closest(
        ".ant-card",
      ) as HTMLElement;
      expect(within(card).getByText(touches)).toBeTruthy();
      expect(within(card).getByText(decides)).toBeTruthy();
      expect(within(card).getByText("sales.case.read")).toBeTruthy();
    }
    expect(screen.getByText("v2.1.0")).toBeTruthy();
    expect(screen.getAllByText("Chạy lại an toàn")).toHaveLength(3);
  });

  it("says there is none, and says why when the list cannot be read", async () => {
    show();
    expect(await screen.findByText("Chưa có kết nối nào")).toBeTruthy();
    cleanup();
    listIntegrations.mockRejectedValueOnce(new Error("down"));
    show();
    expect(await screen.findByRole("button", { name: /Thử lại/ })).toBeTruthy();
    expect(screen.queryByText("Chưa có kết nối nào")).toBeNull();
  });
});
