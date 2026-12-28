import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { UiProvider } from "@dw/ui";

let scopes: string[] = [];
vi.mock("../../../lib/auth/auth-context", () => ({
  useAuth: () => ({
    displayName: "An Nguyễn",
    active: { workspaceName: "Sales" },
    roles: ["approver"],
    scopes,
    hasScope: (scope: string) => scopes.includes(scope),
  }),
}));
const listAdminRoles = vi.fn(async () => [
  {
    key: "org_admin",
    name: "Quản trị",
    scopes: ["platform.roles.write"],
  },
]);
vi.mock("../../../lib/session", () => ({
  apiClient: () => ({ listAdminRoles }),
}));
vi.mock("../../../components/admin/members-manager", () => ({
  MembersManager: () => <p>danh sách thành viên</p>,
}));
vi.mock("../../../components/admin/temporary-grants", () => ({
  TemporaryGrants: () => <p>quyền tạm</p>,
}));

import AdminPage from "../page";
import { roleLabel } from "../../../lib/nav/roles";
import { scopeLabel } from "../../../lib/nav/scopes";

const show = () =>
  render(
    <UiProvider>
      <AdminPage />
    </UiProvider>,
  );

afterEach(() => {
  cleanup();
  listAdminRoles.mockClear();
});

describe("Vai trò và quyền", () => {
  it("shows only their own roles and rights to someone who manages neither", () => {
    scopes = ["knowledge.read", "platform.members.read"];
    show();
    expect(screen.getByText("Quyền của bạn")).toBeTruthy();
    expect(screen.getByText(roleLabel("approver"))).toBeTruthy();
    for (const scope of scopes)
      expect(screen.getByText(scopeLabel(scope))).toBeTruthy();
    // No one else, no other role, and nothing of them asked for.
    expect(screen.queryByText("danh sách thành viên")).toBeNull();
    expect(screen.queryByText("quyền tạm")).toBeNull();
    expect(listAdminRoles).not.toHaveBeenCalled();
  });

  it("shows the members and every role to whoever manages them", async () => {
    scopes = ["platform.members.write", "platform.roles.read"];
    show();
    expect(screen.getByText("danh sách thành viên")).toBeTruthy();
    expect(
      await screen.findByText(roleLabel("org_admin", "Quản trị")),
    ).toBeTruthy();
  });
});

// This repository ships no context; the shell is tested with two invented ones.
vi.mock(
  "../../../lib/nav/registry",
  () => import("../../../lib/testing/sample-nav"),
);
