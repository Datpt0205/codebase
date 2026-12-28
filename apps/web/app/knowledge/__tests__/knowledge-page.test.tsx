import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { UiProvider } from "@dw/ui";

// Admins and heads publish the company's knowledge
// (`knowledge.write`); "Mọi công ty" follows `knowledge.publish_global`, the
// scope the route, the job queue and the gateway ask for, not a role name.

const scopes = vi.hoisted(() => ({ held: [] as string[] }));
vi.mock("../../../lib/auth/auth-context", () => ({
  useAuth: () => ({
    hasScope: (scope: string) => scopes.held.includes(scope),
    hasRole: () => false,
    active: { workspaceId: "w-1" },
  }),
}));
vi.mock("../../../lib/use-fill-height", () => ({
  useFillHeight: () => ({ tableRef: { current: null }, y: undefined }),
}));
const api = vi.hoisted(() => ({
  listKnowledgeDocuments: vi.fn(async () => ({ items: [], next_cursor: null })),
  uploadKnowledgeDocument: vi.fn(),
  getIngestJob: vi.fn(),
}));
vi.mock("../../../lib/session", () => ({ apiClient: () => api }));

import KnowledgePage from "../page";

function openForm() {
  render(
    <UiProvider>
      <KnowledgePage />
    </UiProvider>,
  );
  fireEvent.click(screen.getByText("Thêm tài liệu").closest("button")!);
  fireEvent.mouseDown(screen.getByLabelText("Phạm vi"));
}

afterEach(() => {
  cleanup();
  scopes.held = [];
});

describe("who publishes knowledge", () => {
  it("offers a writer the company, and every company only with the scope", async () => {
    scopes.held = ["knowledge.read", "knowledge.write"];
    openForm();

    expect(
      (await screen.findAllByText("Chỉ công ty này")).length,
    ).toBeGreaterThan(0);
    const global = await screen.findByTitle(
      "Mọi công ty — chỉ quản trị nền tảng",
    );
    expect(global.getAttribute("aria-disabled")).toBe("true");
  });

  it("enables every company for a holder of knowledge.publish_global", async () => {
    scopes.held = [
      "knowledge.read",
      "knowledge.write",
      "knowledge.publish_global",
    ];
    openForm();

    const global = await screen.findByTitle("Mọi công ty");
    expect(global.getAttribute("aria-disabled")).toBe("false");
  });

  it("shows no upload to a reader without knowledge.write", () => {
    scopes.held = ["knowledge.read"];
    render(
      <UiProvider>
        <KnowledgePage />
      </UiProvider>,
    );
    expect(screen.queryByText("Thêm tài liệu")).toBeNull();
  });

  it("says a file is being worked on by the word the server answers", async () => {
    scopes.held = ["knowledge.read", "knowledge.write"];
    const job = {
      job_id: "j-1",
      status: "processing",
      title: "Quy định",
      filename: "quy-dinh.txt",
      scope: "tenant",
      attempts: 1,
      error: null,
      warnings: [],
      document_id: null,
      chunk_count: null,
      created_at: "2026-12-26T01:00:00Z",
      updated_at: "2026-12-26T01:00:00Z",
    };
    api.uploadKnowledgeDocument.mockResolvedValue(job);
    api.getIngestJob.mockResolvedValue(job);
    render(
      <UiProvider>
        <KnowledgePage />
      </UiProvider>,
    );
    fireEvent.click(screen.getByText("Thêm tài liệu").closest("button")!);
    fireEvent.change(await screen.findByLabelText("Tiêu đề"), {
      target: { value: "Quy định" },
    });
    fireEvent.change(document.querySelector("input[type=file]")!, {
      target: { files: [new File(["x"], "quy-dinh.txt")] },
    });
    const send = screen.getByText("Tải lên").closest("button")!;
    await waitFor(() => expect(send.disabled).toBe(false));
    fireEvent.click(send);
    expect(await screen.findByText("Đang xử lý")).toBeTruthy();
  });
});
