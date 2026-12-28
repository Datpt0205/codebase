import {
  cleanup,
  fireEvent,
  render,
  screen,
  within,
} from "@testing-library/react";
import { afterEach, beforeAll, describe, expect, it } from "vitest";
import { AppShell, BarStatus, UiProvider } from "@dw/ui";

beforeAll(() => {
  // antd's responsive helpers ask for media queries jsdom does not implement.
  Object.defineProperty(window, "matchMedia", {
    writable: true,
    value: (query: string) => ({
      matches: false,
      media: query,
      onchange: null,
      addListener: () => {},
      removeListener: () => {},
      addEventListener: () => {},
      removeEventListener: () => {},
      dispatchEvent: () => false,
    }),
  });
});

afterEach(cleanup);

const page = (href: string, label: string) => ({
  key: href,
  label: <a href={href}>{label}</a>,
});

/** The shape `app-frame.tsx` hands the shell for a Sales case owner. */
const ITEMS = [
  page("/sales", "Việc cần làm"),
  page("/sales/inbox", "Hộp thư"),
  page("/sales/quotes", "Báo giá"),
  page("/sales/orders", "Đơn hàng"),
  {
    key: "group:sales-setup",
    label: "Thiết lập DWA",
    children: [
      page("/sales/layouts", "Mẫu PO"),
      page("/sales/overview", "Tổng quan quy trình"),
    ],
  },
];

function shell(selectedKey: string) {
  return render(
    <UiProvider>
      <AppShell brand="DW" navItems={ITEMS} selectedKey={selectedKey}>
        <p>Trang</p>
      </AppShell>
    </UiProvider>,
  );
}

/** The sidebar (the drawer holds a second navigation once open). */
function sidebar(): HTMLElement {
  return document.querySelector(".ant-layout-sider") as HTMLElement;
}

/** The section titled `label` in the sidebar. */
function section(label: string): HTMLElement {
  return within(sidebar())
    .getByText(label)
    .closest(".ant-menu-submenu") as HTMLElement;
}

afterEach(() => window.localStorage.clear());

describe("what a context says of its worker", () => {
  it("stands on the bar, not over the page", () => {
    render(
      <UiProvider>
        <AppShell brand="DW" navItems={ITEMS}>
          <BarStatus>
            <p>DWA đang chờ</p>
          </BarStatus>
          <p>Trang</p>
        </AppShell>
      </UiProvider>,
    );
    expect(
      screen.getByText("DWA đang chờ").closest(".ant-layout-header"),
    ).not.toBeNull();
    expect(
      screen.getByText("Trang").closest(".ant-layout-content")!.textContent,
    ).toBe("Trang");
  });
});

describe("the shell's sidebar", () => {
  it("lists the pages in the order given, each a link, the section of the page on screen open", () => {
    shell("/sales/layouts");
    const links = within(sidebar())
      .getAllByRole("link")
      .map((a) => a.textContent);
    expect(links).toEqual([
      "Việc cần làm",
      "Hộp thư",
      "Báo giá",
      "Đơn hàng",
      "Mẫu PO",
      "Tổng quan quy trình",
    ]);
    expect(section("Thiết lập DWA").className).toContain(
      "ant-menu-submenu-open",
    );
  });

  it("keeps a section closed while the page on screen is outside it", () => {
    shell("/sales/orders");
    expect(section("Thiết lập DWA").className).not.toContain(
      "ant-menu-submenu-open",
    );
  });

  it("marks the section holding the page on screen", () => {
    shell("/sales/layouts");
    expect(section("Thiết lập DWA").className).toContain(
      "ant-menu-submenu-selected",
    );
  });

  it("opens a section by its title from the keyboard, and keeps it open after a reload", () => {
    shell("/sales");
    const title = section("Thiết lập DWA").querySelector(
      ".ant-menu-submenu-title",
    ) as HTMLElement;
    expect(title.getAttribute("role")).toBe("menuitem");
    expect(title.getAttribute("tabindex")).not.toBeNull();
    fireEvent.click(title);
    expect(section("Thiết lập DWA").className).toContain(
      "ant-menu-submenu-open",
    );
    cleanup();
    shell("/sales");
    expect(section("Thiết lập DWA").className).toContain(
      "ant-menu-submenu-open",
    );
  });

  it("folds to its icons and back, and remembers the choice", () => {
    shell("/sales");
    fireEvent.click(screen.getByRole("button", { name: "Thu gọn menu" }));
    expect(sidebar().className).toContain("ant-layout-sider-collapsed");
    cleanup();
    shell("/sales");
    expect(sidebar().className).toContain("ant-layout-sider-collapsed");
    fireEvent.click(screen.getByRole("button", { name: "Mở rộng menu" }));
    expect(sidebar().className).not.toContain("ant-layout-sider-collapsed");
  });

  it("folded, draws antd's dividers between the groups, never their labels", () => {
    // Groups as the app frame hands them (fixed labels over their pages);
    // folded, a label has no room on the rail and became a grey block when
    // CSS drew it: antd's own divider stands in for it.
    render(
      <UiProvider>
        <AppShell
          brand="DW"
          selectedKey="/sales"
          navItems={[
            {
              key: "g:work",
              type: "group",
              label: "Chung",
              children: [page("/sales", "Việc cần làm")],
            },
            {
              key: "g:setup",
              type: "group",
              label: "Thiết lập DWA",
              children: [page("/sales/rules", "Quy tắc")],
            },
          ]}
        >
          <p>Trang</p>
        </AppShell>
      </UiProvider>,
    );
    const titles = () =>
      sidebar().querySelectorAll(".ant-menu-item-group-title").length;
    expect(titles()).toBe(2);
    fireEvent.click(screen.getByRole("button", { name: "Thu gọn menu" }));
    expect(titles()).toBe(0);
    expect(sidebar().querySelectorAll(".ant-menu-item-divider").length).toBe(1);
    expect(within(sidebar()).getAllByRole("link").length).toBe(2);
  });

  it("lists every page in the drawer, every section open", () => {
    shell("/sales");
    fireEvent.click(screen.getByRole("button", { name: "Mở menu" }));
    const drawer = screen.getByRole("dialog");
    for (const label of [
      "Việc cần làm",
      "Hộp thư",
      "Báo giá",
      "Đơn hàng",
      "Mẫu PO",
      "Tổng quan quy trình",
    ]) {
      expect(within(drawer).getByRole("link", { name: label })).toBeTruthy();
    }
  });
});
