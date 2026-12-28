import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";

vi.mock("../../../lib/auth/auth-context", () => ({
  useAuth: () => ({ active: { workspaceId: "ws-1" } }),
}));

const listMemoryItems = vi.fn();
vi.mock("../../../lib/session", () => ({
  apiClient: () => ({ listMemoryItems }),
}));

import MemoryPage from "../page";

afterEach(cleanup);

function fact(id: string, content: string, valid_until: string | null) {
  return {
    memory_id: id,
    worker_id: "demo",
    memory_type: "semantic",
    content,
    confidence: 0.9,
    classification: "internal",
    provenance_count: 2,
    valid_from: "2026-12-01T03:00:00Z",
    valid_until,
    created_by_run_id: "11111111-0000-4000-8000-000000000001",
  };
}

it("marks a fact a newer one took the place of, and only that one", async () => {
  listMemoryItems.mockResolvedValue({
    items: [
      fact("m-2", "Ký ngày 20/10.", null),
      fact("m-1", "Ký ngày 15/10.", "2026-12-05T03:00:00Z"),
    ],
    next_cursor: null,
  });
  render(<MemoryPage />);

  const card = (text: string) =>
    screen.getByText(text).closest<HTMLElement>(".ant-card")!;
  await screen.findByText("Ký ngày 15/10.");
  expect(
    within(card("Ký ngày 15/10.")).getByText(/Đã bị thay ngày 05\/12\/2026/),
  ).toBeTruthy();
  expect(within(card("Ký ngày 20/10.")).queryByText(/Đã bị thay/)).toBeNull();
});
