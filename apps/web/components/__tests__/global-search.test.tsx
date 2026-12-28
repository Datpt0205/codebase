import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { UiProvider } from "@dw/ui";

const router = vi.hoisted(() => ({ push: vi.fn() }));
vi.mock("next/navigation", () => ({ useRouter: () => router }));

import { NAV_ITEMS } from "../../lib/nav/registry";
import { GlobalSearch } from "../global-search";

afterEach(cleanup);

const search = (home: string, text: string) => {
  render(
    <UiProvider>
      <GlobalSearch pages={NAV_ITEMS.filter((page) => page.href === home)} />
    </UiProvider>,
  );
  fireEvent.change(screen.getByLabelText("Tìm kiếm"), {
    target: { value: text },
  });
};

describe("the page search", () => {
  it("opens a page by its name, typed without its marks", async () => {
    search("/audit", "nhat ky");
    fireEvent.click(await screen.findByText("Nhật ký kiểm toán"));
    expect(router.push).toHaveBeenCalledWith("/audit");
  });

  it("offers no page the person cannot open", () => {
    search("/approvals", "nhat ky");
    expect(screen.queryByText("Nhật ký kiểm toán")).toBeNull();
  });
});
