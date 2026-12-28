import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { ICON_NAMES, Icon } from "@dw/ui";
import { NAV } from "../../lib/nav/registry";
import { isNavGroup, type NavEntry } from "../../lib/nav/types";

afterEach(cleanup);

/** Every icon the nav names, groups opened up. */
function navIcons(
  entries: readonly NavEntry[],
): { label: string; icon: unknown }[] {
  return entries.flatMap((entry) => [
    { label: entry.label, icon: entry.icon },
    ...(isNavGroup(entry) ? navIcons(entry.items) : []),
  ]);
}

describe("the product's own icons (the prototype's set)", () => {
  it("draws every icon as a stroked line in the text's colour, hidden from a reader", () => {
    const { container } = render(
      <>
        {ICON_NAMES.map((name) => (
          <Icon key={name} name={name} />
        ))}
      </>,
    );
    const svgs = container.querySelectorAll("svg");
    expect(svgs).toHaveLength(ICON_NAMES.length);
    for (const svg of svgs) {
      expect(svg.getAttribute("viewBox")).toBe("0 0 24 24");
      expect(svg.getAttribute("stroke")).toBe("currentColor");
      expect(svg.childElementCount).toBeGreaterThan(0);
      expect(svg.parentElement?.getAttribute("aria-hidden")).toBe("true");
    }
  });

  it("is an image with a name only when it is given one", () => {
    render(<Icon name="bell" aria-label="Thông báo" />);
    expect(screen.getByRole("img", { name: "Thông báo" })).toBeTruthy();
  });

  it("is the only set the sidebar draws: no page keeps a library's icon", () => {
    const foreign = navIcons(NAV).filter(
      ({ icon }) =>
        !String((icon as { displayName?: string }).displayName).startsWith(
          "Icon(",
        ),
    );
    expect(foreign.map(({ label }) => label)).toEqual([]);
  });
});
