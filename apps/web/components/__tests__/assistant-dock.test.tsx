import {
  act,
  cleanup,
  fireEvent,
  render,
  renderHook,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  AppShell,
  UiProvider,
  useAssistantDock,
  useDockThread,
  type DockAssistant,
  type DockConversationProps,
  type DockListProps,
} from "@dw/ui";

let scopes: string[] = [];
vi.mock("../../lib/auth/auth-context", () => ({
  useAuth: () => ({
    principalId: "u-1",
    hasScope: (scope: string) => scopes.includes(scope),
  }),
}));

import { useAssistants } from "../../lib/assistants/registry";

const original = window.matchMedia;

/** A screen ``width`` px wide, as antd's breakpoints ask it. */
function widthOf(width: number) {
  window.matchMedia = ((query: string) => {
    const min = /min-width:\s*(\d+)px/.exec(query);
    const max = /max-width:\s*(\d+)px/.exec(query);
    const matches =
      (!min || width >= Number(min[1])) && (!max || width <= Number(max[1]));
    return {
      matches,
      media: query,
      onchange: null,
      addListener: () => {},
      removeListener: () => {},
      addEventListener: () => {},
      removeEventListener: () => {},
      dispatchEvent: () => false,
    };
  }) as typeof window.matchMedia;
}

/** A context's assistant, drawn by nothing but what the shell hands it. */
function assistant(id: string, short: string, path: string): DockAssistant {
  return {
    id,
    short,
    name: `Trợ lý ${short}`,
    paths: [path],
    searchHint: "Tìm",
    List: ({ onOpen, query }: DockListProps) => (
      <button
        type="button"
        onClick={() =>
          onOpen({ kind: "thread", key: `${id}-case`, title: `Hồ sơ ${short}` })
        }
      >
        Danh sách {short} {query}
      </button>
    ),
    Conversation: ({ target, extras }: DockConversationProps) => (
      <p>
        Trò chuyện {short}: {target.kind === "new" ? "mới" : target.key}{" "}
        {typeof extras === "string" ? extras : ""}
      </p>
    ),
  };
}

const DWA = assistant("dwa", "DWA", "/sales");
const DWB = assistant("dwb", "DWB", "/purchasing");
const MEMORY = "dw.assistant.last:u-1";

function shell(
  assistants: DockAssistant[],
  pathname: string,
  page: React.ReactNode = <p>Trang</p>,
  request?: { assistant: string; session: string | null; at: string },
) {
  return render(
    <UiProvider>
      <AppShell
        brand="DW"
        navItems={[]}
        assistant={{ assistants, pathname, memoryKey: MEMORY, request }}
      >
        {page}
      </AppShell>
    </UiProvider>,
  );
}

const launcher = () => screen.queryByRole("button", { name: "Hỏi DW" });
const open = () => fireEvent.click(launcher()!);
const switchOf = () =>
  screen.queryByRole("radiogroup", { name: "Chọn trợ lý" });

beforeEach(() => window.localStorage.clear());
afterEach(() => {
  cleanup();
  window.matchMedia = original;
  scopes = [];
});

describe("which DW, by the person's roles", () => {
  it.each([
    [["sales.case.read"], []],
    [["approvals.read"], []],
  ])("offers %j the assistants %j", (held, offered) => {
    scopes = held;
    const { result } = renderHook(() => useAssistants());
    expect(result.current.map((a) => a.id)).toEqual(offered);
  });

  it("puts one launcher on the bar of any page, and none for someone offered no assistant", () => {
    widthOf(1280);
    shell([DWA], "/approvals");
    expect(launcher()).not.toBeNull();
    cleanup();
    shell([], "/approvals");
    expect(launcher()).toBeNull();
  });

  it("draws no switch for one DW, and DWA / DWB for a holder of both", async () => {
    widthOf(1280);
    shell([DWA], "/");
    open();
    expect(await screen.findByText(/Danh sách DWA/)).toBeTruthy();
    expect(switchOf()).toBeNull();
    cleanup();
    shell([DWA, DWB], "/");
    open();
    expect(await screen.findByText(/Danh sách DWA/)).toBeTruthy();
    expect(switchOf()).not.toBeNull();
    fireEvent.click(screen.getByText("DWB"));
    expect(await screen.findByText(/Danh sách DWB/)).toBeTruthy();
  });
});

describe("the default when the panel opens", () => {
  it("is the page's own DW", async () => {
    widthOf(1280);
    shell([DWA, DWB], "/purchasing/requests");
    open();
    expect(await screen.findByText(/Danh sách DWB/)).toBeTruthy();
  });

  it("is the one used last elsewhere, remembered per person", async () => {
    widthOf(1280);
    shell([DWA, DWB], "/");
    open();
    fireEvent.click(await screen.findByText("DWB"));
    expect(window.localStorage.getItem(MEMORY)).toBe("dwb");
    cleanup();
    shell([DWA, DWB], "/approvals");
    open();
    expect(await screen.findByText(/Danh sách DWB/)).toBeTruthy();
  });

  it("never opens an assistant the person was not offered, whatever was remembered", async () => {
    widthOf(1280);
    window.localStorage.setItem(MEMORY, "dwb");
    shell([DWA], "/");
    open();
    expect(await screen.findByText(/Danh sách DWA/)).toBeTruthy();
    expect(screen.queryByText(/DWB/)).toBeNull();
  });

  it("opens at what an old Hỏi đáp address named", async () => {
    widthOf(1280);
    shell([DWA, DWB], "/purchasing", <p>Trang</p>, {
      assistant: "dwb",
      session: "s-9",
      at: "1",
    });
    expect(await screen.findByText(/Trò chuyện DWB: s-9/)).toBeTruthy();
  });
});

/** A case page registering its case with the panel. */
function CasePage({ extras }: { extras?: string }) {
  useDockThread({
    assistant: "dwa",
    threadKey: "order:c-1",
    title: "SAKURA SA · PO 100103603",
    extras,
    page: true,
  });
  return <p>Trang hồ sơ</p>;
}

describe("a case's conversation", () => {
  it("opens docked on its page on a desktop, with what the page handed it", async () => {
    widthOf(1280);
    shell([DWA, DWB], "/sales/orders/c-1", <CasePage extras="nút của trang" />);
    expect(
      await screen.findByText(/Trò chuyện DWA: order:c-1 nút của trang/),
    ).toBeTruthy();
    expect(screen.getByText("SAKURA SA · PO 100103603")).toBeTruthy();
    expect(launcher()!.getAttribute("aria-pressed")).toBe("true");
  });

  it("waits for the launcher on a phone, then opens at the page's case", async () => {
    widthOf(390);
    shell([DWA, DWB], "/sales/orders/c-1", <CasePage />);
    expect(screen.queryByText(/Trò chuyện DWA/)).toBeNull();
    open();
    expect(await screen.findByText(/Trò chuyện DWA: order:c-1/)).toBeTruthy();
  });

  it.each([
    [390, "false"],
    [1280, "true"],
  ])(
    "gives the page its place at %i px when something in it opens the page",
    async (width, stillOpen) => {
      widthOf(width);
      function ToPage() {
        const dock = useAssistantDock();
        return <button onClick={() => dock?.showPage()}>Mở ở trang</button>;
      }
      shell(
        [DWA],
        "/sales/orders/c-1",
        <>
          <CasePage />
          <ToPage />
        </>,
      );
      if (width === 390) open();
      await screen.findByText(/Trò chuyện DWA: order:c-1/);
      expect(launcher()!.getAttribute("aria-pressed")).toBe("true");
      fireEvent.click(screen.getByText("Mở ở trang"));
      await waitFor(() =>
        expect(launcher()!.getAttribute("aria-pressed")).toBe(stillOpen),
      );
    },
  );

  it("opens from the list inside the panel, and goes back to the list", async () => {
    widthOf(1280);
    shell([DWA], "/");
    open();
    fireEvent.click(await screen.findByText(/Danh sách DWA/));
    expect(await screen.findByText(/Trò chuyện DWA: dwa-case/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Về danh sách" }));
    expect(await screen.findByText(/Danh sách DWA/)).toBeTruthy();
  });

  it("expands to the list beside the conversation", async () => {
    widthOf(1280);
    shell([DWA], "/");
    open();
    fireEvent.click(await screen.findByText(/Danh sách DWA/));
    fireEvent.click(screen.getByRole("button", { name: "Mở rộng" }));
    expect(await screen.findByText(/Danh sách DWA/)).toBeTruthy();
    expect(screen.getByText(/Trò chuyện DWA: dwa-case/)).toBeTruthy();
  });

  it("hands the search to the context once typing pauses", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      widthOf(1280);
      shell([DWA], "/");
      open();
      fireEvent.change(
        await screen.findByRole("textbox", {
          name: "Tìm trong cuộc trò chuyện với DWA",
        }),
        { target: { value: "sakura" } },
      );
      expect(screen.queryByText(/Danh sách DWA sakura/)).toBeNull();
      await act(async () => {
        vi.advanceTimersByTime(400);
      });
      await waitFor(() =>
        expect(screen.getByText(/Danh sách DWA sakura/)).toBeTruthy(),
      );
    } finally {
      vi.useRealTimers();
    }
  });
});
