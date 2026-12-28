import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest";
import { App } from "antd";
import { ApiError } from "@dw/api-client";

let roles = ["org_admin"];
let principalId = "u-1";
vi.mock("../../lib/auth/auth-context", () => ({
  useAuth: () => ({
    active: { workspaceId: "ws-1" },
    roles,
    principalId,
  }),
}));

const grantMember = vi.fn();
const setMemberPermissionSets = vi.fn();
// What the catalog, the sets and the separation-of-duties rules answer; a
// test sets them, `afterEach` puts them back.
let roleScopes: Record<string, string[]> = {};
let permissionSets: { key: string; name: string; scopes: string[] }[] = [];
let sodRules: unknown[] = [];
vi.mock("../../lib/session", () => ({
  apiClient: () => ({
    grantMember,
    listWorkspaceMembers: async () => [
      member("u-1", "Lan Phạm", "lan@x.vn", ["member"]),
      // "Nhân viên" granted beside the DW role, as admins did until ADR 0031.
      member("u-2", "An Nguyễn", "an@x.vn", ["member", "sales_pic"]),
      // A role the catalog does not have: kept as it is on save.
      member("u-3", "Diệu Hoàng", "dieu@x.vn", ["sales_pic", "legacy_role"]),
      member("u-4", "Hùng IT", "hung@x.vn", ["org_admin"]),
      // An account an automated lane acts as: no email, nobody signs in.
      {
        ...member("u-5", "DWA (tài khoản dịch vụ)", "", ["sales_dwa"]),
        email: null,
        service: true,
      },
    ],
    setMemberPermissionSets,
    listGrantCandidates: async () => [],
    listPermissionSets: async () => permissionSets,
    listSeparationOfDuties: async () => sodRules,
    listAdminRoles: async () => [
      role("member", "Member", { assignable: false }),
      role("approver", "Approver", { assignable: false }),
      role("sales_pic", "Sales phụ trách (OWNER)"),
      role("sales_head", "Trưởng bộ phận Sales"),
      role("sales_dwa", "DWA (tài khoản dịch vụ)", { assignable: false }),
      role("purchasing_pic", "Nhân viên mua hàng"),
      // A role of the deleted `dw_purchasing` context: not offered (273e53e813f1).
      role("purchasing_buyer", "Buyer (cũ)", { assignable: false }),
      role("purchasing_dwb", "DWB (tài khoản dịch vụ)", { assignable: false }),
      role("org_admin", "Organisation admin", { administrative: true }),
    ],
    listLoginAccounts: async () => [],
  }),
}));

import { MembersManager } from "../admin/members-manager";
import { composeRoleKeys, dwGroups, readPicks } from "../admin/role-picker";

function role(
  key: string,
  name: string,
  { assignable = true, administrative = false } = {},
) {
  return {
    key,
    name,
    scopes: roleScopes[key] ?? [],
    administrative,
    assignable,
  };
}

function member(id: string, name: string, email: string, roleKeys: string[]) {
  return {
    user_id: id,
    email,
    display_name: name,
    department: "general",
    role_keys: roleKeys,
    permission_set_keys: [],
  };
}

const DWA = "DWA Đơn hàng & Báo giá";
const DWB = "DWB Purchasing";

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

afterEach(() => {
  cleanup();
  grantMember.mockReset();
  setMemberPermissionSets.mockReset();
  roleScopes = {};
  permissionSets = [];
  sodRules = [];
  roles = ["org_admin"];
  principalId = "u-1";
});

function show() {
  render(
    <App>
      <MembersManager />
    </App>,
  );
}

const isDisabled = (el: HTMLElement) => (el as HTMLButtonElement).disabled;

async function row(name: string): Promise<HTMLElement> {
  // The first match is the name; a service account's role tag can read the same.
  const [label] = await screen.findAllByText(name);
  return label!.closest("li") as HTMLElement;
}

/** The visible options of the select named `label`, once it is opened. */
async function openOptions(label: string): Promise<HTMLElement[]> {
  fireEvent.mouseDown(screen.getByRole("combobox", { name: label }));
  return waitFor(() => {
    const open = [
      ...document.querySelectorAll<HTMLElement>(
        ".ant-select-dropdown:not(.ant-select-dropdown-hidden)",
      ),
    ].at(-1);
    const options = [
      ...(open?.querySelectorAll<HTMLElement>(".ant-select-item-option") ?? []),
    ];
    expect(options.length).toBeGreaterThan(0);
    return options;
  });
}

async function pick(label: string, option: string) {
  const options = await openOptions(label);
  const found = options.find((o) => o.textContent === option);
  expect(found, `${label} offers ${option}`).toBeTruthy();
  fireEvent.click(found!);
}

function saveButton(r: HTMLElement): HTMLElement {
  return within(r).getByRole("button", { name: /Lưu$/ });
}

describe("role picks, read and composed", () => {
  const catalog = [
    role("member", "Member", { assignable: false }),
    role("sales_pic", "OWNER"),
    role("sales_head", "Head"),
    role("purchasing_pic", "Buyer"),
    role("org_admin", "Admin", { administrative: true }),
  ];
  const groups = dwGroups();

  it("finds one DW per context the nav registry declares", () => {
    expect(groups).toEqual([
      { prefix: "sales_", product: DWA, prefixes: ["sales_"] },
      // NVL and CCDC are one DW with one role prefix (273e53e813f1).
      { prefix: "purchasing_", product: DWB, prefixes: ["purchasing_"] },
    ]);
  });

  it("reads one role per DW and the admin flag, keeping every other key", () => {
    const { picks, kept } = readPicks(
      ["member", "sales_pic", "sales_head", "org_admin", "platform_admin"],
      catalog,
      groups,
    );
    expect(picks).toEqual({
      dw: { sales_: "sales_pic", purchasing_: null },
      admin: true,
    });
    expect(kept).toEqual(["member", "sales_head", "platform_admin"]);
    expect(composeRoleKeys(picks, kept).sort()).toEqual(
      [
        "member",
        "org_admin",
        "platform_admin",
        "sales_head",
        "sales_pic",
      ].sort(),
    );
  });

  it("composes “Nhân viên” alone from no pick, never an empty grant", () => {
    expect(
      composeRoleKeys({
        dw: { sales_: null, purchasing_: null },
        admin: false,
      }),
    ).toEqual(["member"]);
  });
});

describe("member roles on the members screen", () => {
  it("shows the DW role in its select and a role no longer offered as kept", async () => {
    show();
    const dieu = await row("Diệu Hoàng");
    await waitFor(() =>
      expect(within(dieu).getByText("Sales phụ trách (OWNER)")).toBeTruthy(),
    );
    expect(within(dieu).getByText("Giữ nguyên khi lưu:")).toBeTruthy();
    expect(within(dieu).getByText("Vai khác")).toBeTruthy();
    expect(isDisabled(saveButton(dieu))).toBe(true);
  });

  // UAT, 2026-12-07: "Nhân viên — giữ nguyên khi lưu" beside every admin and
  // service account. It is the base every role includes, not a kept role.
  it("never shows “Nhân viên” as a role kept from before", async () => {
    show();
    const an = await row("An Nguyễn");
    await waitFor(() =>
      expect(within(an).getByText("Sales phụ trách (OWNER)")).toBeTruthy(),
    );
    expect(within(an).queryByText("Nhân viên")).toBeNull();
    expect(within(an).queryByText("Giữ nguyên khi lưu:")).toBeNull();
    const lan = await row("Lan Phạm");
    expect(within(lan).queryByText("Giữ nguyên khi lưu:")).toBeNull();
  });

  it("lists no hidden role in any picker", async () => {
    show();
    await row("Lan Phạm");
    await waitFor(() =>
      expect(
        screen.getByRole("combobox", { name: `${DWA} của Lan Phạm` }),
      ).toBeTruthy(),
    );
    const dwa = (await openOptions(`${DWA} của Lan Phạm`)).map(
      (o) => o.textContent,
    );
    expect(dwa).toEqual([
      "Không",
      "Sales phụ trách (OWNER)",
      "Trưởng bộ phận Sales",
    ]);
    const dwb = (await openOptions(`${DWB} của Lan Phạm`)).map(
      (o) => o.textContent,
    );
    expect(dwb).toEqual(["Không", "Nhân viên mua hàng"]);
  });

  it("composes the role keys from the selects, keeping what it does not show", async () => {
    grantMember.mockResolvedValue({ user_id: "u-1" });
    show();
    const lan = await row("Lan Phạm");
    await waitFor(() =>
      expect(
        screen.getByRole("combobox", { name: `${DWA} của Lan Phạm` }),
      ).toBeTruthy(),
    );
    await pick(`${DWA} của Lan Phạm`, "Trưởng bộ phận Sales");
    await pick(`${DWB} của Lan Phạm`, "Nhân viên mua hàng");
    await waitFor(() => expect(isDisabled(saveButton(lan))).toBe(false));
    fireEvent.click(saveButton(lan));
    await waitFor(() => expect(grantMember).toHaveBeenCalledTimes(1));
    expect([...grantMember.mock.calls[0]![0].roleKeys].sort()).toEqual([
      "member",
      "purchasing_pic",
      "sales_head",
    ]);
  });

  it("takes a DW role away with “Không” and keeps a role the catalog lacks", async () => {
    grantMember.mockResolvedValue({ user_id: "u-3" });
    show();
    const dieu = await row("Diệu Hoàng");
    await waitFor(() =>
      expect(within(dieu).getByText("Sales phụ trách (OWNER)")).toBeTruthy(),
    );
    await pick(`${DWA} của Diệu Hoàng`, "Không");
    await pick(`${DWB} của Diệu Hoàng`, "Nhân viên mua hàng");
    await waitFor(() => expect(isDisabled(saveButton(dieu))).toBe(false));
    fireEvent.click(saveButton(dieu));
    await waitFor(() => expect(grantMember).toHaveBeenCalledTimes(1));
    expect([...grantMember.mock.calls[0]![0].roleKeys].sort()).toEqual([
      "legacy_role",
      "purchasing_pic",
    ]);
  });

  it("lets a DW role go while the kept “Nhân viên” stays", async () => {
    show();
    const an = await row("An Nguyễn");
    await waitFor(() =>
      expect(within(an).getByText("Sales phụ trách (OWNER)")).toBeTruthy(),
    );
    // "Nhân viên" is kept, so taking OWNER away still leaves a role to send.
    await pick(`${DWA} của An Nguyễn`, "Không");
    await waitFor(() => expect(isDisabled(saveButton(an))).toBe(false));
  });

  it("offers “Quản trị hệ thống” to a platform admin only, with the reason", async () => {
    show();
    const lan = await row("Lan Phạm");
    const box = await within(lan).findByRole("checkbox", {
      name: "Quản trị hệ thống của Lan Phạm",
    });
    expect(isDisabled(box)).toBe(true);
    cleanup();

    roles = ["platform_admin"];
    grantMember.mockResolvedValue({ user_id: "u-1" });
    show();
    const lan2 = await row("Lan Phạm");
    const live = await within(lan2).findByRole("checkbox", {
      name: "Quản trị hệ thống của Lan Phạm",
    });
    expect(isDisabled(live)).toBe(false);
    fireEvent.click(live);
    await waitFor(() => expect(isDisabled(saveButton(lan2))).toBe(false));
    fireEvent.click(saveButton(lan2));
    await waitFor(() => expect(grantMember).toHaveBeenCalledTimes(1));
    expect([...grantMember.mock.calls[0]![0].roleKeys].sort()).toEqual([
      "member",
      "org_admin",
    ]);
  });

  it("grants a new person the roles picked above the list", async () => {
    grantMember.mockResolvedValue({ user_id: "u-9" });
    show();
    await row("Lan Phạm");
    const grant = screen.getByRole("button", { name: /Cấp quyền/ });
    expect(isDisabled(grant)).toBe(true);
    fireEvent.change(screen.getByLabelText("Email"), {
      target: { value: "vy@x.vn" },
    });
    await waitFor(() =>
      expect(screen.getByRole("combobox", { name: DWA })).toBeTruthy(),
    );
    // An email is enough: with no role picked the person is "Nhân viên".
    expect(isDisabled(screen.getByRole("button", { name: /Cấp quyền/ }))).toBe(
      false,
    );
    await pick(DWA, "Sales phụ trách (OWNER)");
    await waitFor(() =>
      expect(
        isDisabled(screen.getByRole("button", { name: /Cấp quyền/ })),
      ).toBe(false),
    );
    fireEvent.click(screen.getByRole("button", { name: /Cấp quyền/ }));
    await waitFor(() => expect(grantMember).toHaveBeenCalledTimes(1));
    expect(grantMember.mock.calls[0]![0]).toMatchObject({
      email: "vy@x.vn",
      roleKeys: ["sales_pic"],
    });
  });

  // Measured on site: the company's admin could not give
  // themselves "Trưởng bộ phận Sales". Work roles are open on an
  // administrator's row; "Quản trị hệ thống" stays the platform admin's, and
  // the save re-states it (the server keeps it either way).
  it.each([
    ["another administrator", "u-1"],
    ["the admin themselves", "u-4"],
  ])(
    "lets an org admin change the work roles of %s, not their admin role",
    async (_who, me) => {
      principalId = me;
      grantMember.mockResolvedValue({ user_id: "u-4" });
      show();
      const hung = await row("Hùng IT");
      await waitFor(() =>
        expect(
          within(hung)
            .getByRole("combobox", { name: `${DWA} của Hùng IT` })
            .closest(".ant-select-disabled"),
        ).toBeNull(),
      );
      const admin = within(hung).getByRole("checkbox", {
        name: "Quản trị hệ thống của Hùng IT",
      }) as HTMLInputElement;
      expect(admin.checked).toBe(true);
      expect(admin.disabled).toBe(true);
      fireEvent.mouseEnter(admin.closest(".inline-block") as HTMLElement);
      expect((await screen.findByRole("tooltip")).textContent).toBe(
        "Chỉ Quản trị toàn quyền mới giao hoặc bỏ vai Quản trị hệ thống.",
      );

      await pick(`${DWA} của Hùng IT`, "Trưởng bộ phận Sales");
      await waitFor(() => expect(isDisabled(saveButton(hung))).toBe(false));
      fireEvent.click(saveButton(hung));
      await waitFor(() => expect(grantMember).toHaveBeenCalledTimes(1));
      expect([...grantMember.mock.calls[0]![0].roleKeys].sort()).toEqual([
        "org_admin",
        "sales_head",
      ]);
    },
  );

  it("still locks a service account's roles for an org admin", async () => {
    show();
    const dwa = await row("DWA (tài khoản dịch vụ)");
    await waitFor(() =>
      expect(
        within(dwa)
          .getByRole("combobox", {
            name: `${DWA} của DWA (tài khoản dịch vụ)`,
          })
          .closest(".ant-select-disabled"),
      ).not.toBeNull(),
    );
    expect(isDisabled(saveButton(dwa))).toBe(true);
  });
});

describe("the members manager sends one Idempotency-Key per press", () => {
  it("reuses it when a role save is retried, and mints a new one after it lands", async () => {
    grantMember
      .mockRejectedValueOnce(new Error("mất mạng"))
      .mockResolvedValue({ userId: "u-1", email: "lan@x.vn", displayName: "" });
    show();
    const lan = await row("Lan Phạm");
    await waitFor(() =>
      expect(
        screen.getByRole("combobox", { name: `${DWA} của Lan Phạm` }),
      ).toBeTruthy(),
    );
    await pick(`${DWA} của Lan Phạm`, "Sales phụ trách (OWNER)");
    await waitFor(() => expect(isDisabled(saveButton(lan))).toBe(false));

    fireEvent.click(saveButton(lan));
    await screen.findByText("mất mạng");
    await waitFor(() =>
      expect(saveButton(lan).className).not.toContain("loading"),
    );
    fireEvent.click(saveButton(lan));
    await waitFor(() => expect(grantMember).toHaveBeenCalledTimes(2));

    // After it lands the list reloads and the row is untouched again: the
    // next change is a new request.
    await waitFor(() => expect(isDisabled(saveButton(lan))).toBe(true));
    await pick(`${DWA} của Lan Phạm`, "Sales phụ trách (OWNER)");
    await waitFor(() => expect(isDisabled(saveButton(lan))).toBe(false));
    fireEvent.click(saveButton(lan));
    await waitFor(() => expect(grantMember).toHaveBeenCalledTimes(3));

    const [first, retry, next] = grantMember.mock.calls.map(
      (call) => call[1] as string,
    );
    expect(first).toMatch(/^[0-9a-f-]{36}$/);
    expect(retry).toBe(first);
    expect(next).not.toBe(first);
  });
});

describe("removing a member (the revoke rail)", () => {
  const bin = (r: HTMLElement, name: string) =>
    within(r).getByRole("button", { name: `Gỡ ${name}` }) as HTMLButtonElement;

  it("locks the bin on the admin's own row, an administrator's and a service account's, and says why", async () => {
    show();
    const lan = await row("Lan Phạm");
    await waitFor(() => expect(bin(lan, "Lan Phạm").disabled).toBe(true));
    expect(
      within(lan).getByText(
        "Bạn không tự gỡ mình khỏi không gian làm việc được.",
      ),
    ).toBeTruthy();
    const hung = await row("Hùng IT");
    expect(bin(hung, "Hùng IT").disabled).toBe(true);
    expect(
      within(hung).getByText(
        "Chỉ Quản trị toàn quyền mới gỡ hoặc đổi đăng nhập của một quản trị viên.",
      ),
    ).toBeTruthy();

    const dwa = await row("DWA (tài khoản dịch vụ)");
    expect(bin(dwa, "DWA (tài khoản dịch vụ)").disabled).toBe(true);
    expect(within(dwa).getByText("Tài khoản dịch vụ")).toBeTruthy();
    expect(within(dwa).getByText(/gỡ ra là việc đó dừng/)).toBeTruthy();
    // Nobody signs in as it: no password to reset, no sign-in to lock.
    expect(
      within(dwa).queryByRole("button", { name: /Đặt lại mật khẩu/ }),
    ).toBeNull();
  });

  it("leaves the bin live on a plain member's row", async () => {
    show();
    const an = await row("An Nguyễn");
    await waitFor(() => expect(bin(an, "An Nguyễn").disabled).toBe(false));
  });
});

// UAT, 2026-12-07: "Lưu" and "Lưu bộ quyền" said nothing, either way.
describe("every save on a member's row says how it went", () => {
  async function lanWithPic(): Promise<HTMLElement> {
    const lan = await row("Lan Phạm");
    await waitFor(() =>
      expect(
        screen.getByRole("combobox", { name: `${DWA} của Lan Phạm` }),
      ).toBeTruthy(),
    );
    await pick(`${DWA} của Lan Phạm`, "Sales phụ trách (OWNER)");
    await waitFor(() => expect(isDisabled(saveButton(lan))).toBe(false));
    return lan;
  }

  it("spins while the role save is out, then says it is saved", async () => {
    let land: (value: unknown) => void = () => {};
    grantMember.mockReturnValue(new Promise((resolve) => (land = resolve)));
    show();
    const lan = await lanWithPic();

    fireEvent.click(saveButton(lan));
    await waitFor(() =>
      expect(saveButton(lan).className).toContain("ant-btn-loading"),
    );
    land({ user_id: "u-1" });

    expect(await screen.findByText("Đã lưu vai của Lan Phạm.")).toBeTruthy();
  });

  it("draws the server's sentence under the row it refused", async () => {
    const sentence =
      "Quản trị thành viên (platform.members.write) và xem giá bán (sales.price.read) không cùng một người: IT không phải Sales.";
    grantMember.mockRejectedValue(
      new ApiError(409, {
        code: "conflict",
        message: sentence,
        details: { rule: "sod_sales_price_vs_member_admin", reason: sentence },
        request_id: "req-1",
      }),
    );
    show();
    const lan = await lanWithPic();

    fireEvent.click(saveButton(lan));

    await waitFor(() => expect(within(lan).getByText(sentence)).toBeTruthy());
    expect(screen.queryByText(/conflict/)).toBeNull();
    expect(screen.queryByText("Đã lưu vai của Lan Phạm.")).toBeNull();
  });

  it("says the permission sets are saved, and draws a refusal under the row", async () => {
    permissionSets = [
      { key: "final_approver", name: "Duyệt bậc cuối", scopes: [] },
    ];
    setMemberPermissionSets
      .mockResolvedValueOnce(undefined)
      .mockRejectedValueOnce(
        new ApiError(409, {
          code: "conflict",
          message: "Bộ quyền này không giao cùng vai hiện có được.",
          details: {},
          request_id: "req-2",
        }),
      );
    show();
    const lan = await row("Lan Phạm");
    fireEvent.click(
      await within(lan).findByRole("button", { name: /Quyền thêm/ }),
    );
    fireEvent.click(await within(lan).findByLabelText("Duyệt bậc cuối"));
    fireEvent.click(within(lan).getByRole("button", { name: /Lưu bộ quyền/ }));
    expect(
      await screen.findByText("Đã lưu bộ quyền của Lan Phạm."),
    ).toBeTruthy();

    // The editor stays open after the save; a second press is refused.
    const again = await row("Lan Phạm");
    fireEvent.click(
      await within(again).findByRole("button", { name: /Lưu bộ quyền/ }),
    );
    await waitFor(() =>
      expect(
        within(again).getByText(
          "Bộ quyền này không giao cùng vai hiện có được.",
        ),
      ).toBeTruthy(),
    );
  }, 20_000);
});

// UAT, 2026-12-07: the company's admin picked "Trưởng bộ phận Sales" for
// themselves and the save was refused in silence. The rules are read from
// the API (the same rows the database enforces), never typed out here.
describe("a role separation of duties forbids is offered disabled, with the rule's sentence", () => {
  const description =
    "Quản trị thành viên (platform.members.write) và xem giá bán (sales.price.read) không cùng một người: IT không phải Sales.";
  const rule = (waiver: unknown = null, waivable = false) => ({
    key: "sod_sales_price_vs_member_admin",
    description,
    left_scopes: ["platform.members.write"],
    right_scopes: ["sales.price.read"],
    waivable,
    waiver,
  });

  function option(options: HTMLElement[], name: string): HTMLElement {
    const found = options.find((o) => o.textContent?.startsWith(name));
    expect(found, `offers ${name}`).toBeTruthy();
    return found!;
  }

  it("on an administrator's row, and not on a plain member's", async () => {
    roleScopes = {
      org_admin: ["platform.members.write"],
      sales_head: ["sales.price.read", "sales.rules.approve"],
    };
    sodRules = [rule()];
    show();
    await row("Hùng IT");
    await waitFor(() =>
      expect(
        screen.getByRole("combobox", { name: `${DWA} của Hùng IT` }),
      ).toBeTruthy(),
    );

    const head = option(
      await openOptions(`${DWA} của Hùng IT`),
      "Trưởng bộ phận Sales",
    );
    expect(head.className).toContain("ant-select-item-option-disabled");
    expect(head.textContent).toContain(description);
    expect(head.getAttribute("title")).toBe(description);
    fireEvent.click(head);
    const hung = await row("Hùng IT");
    expect(isDisabled(saveButton(hung))).toBe(true);

    const lanHead = option(
      await openOptions(`${DWA} của Lan Phạm`),
      "Trưởng bộ phận Sales",
    );
    expect(lanHead.className).not.toContain("ant-select-item-option-disabled");
  });

  it("offers it again once a waivable rule's waiver is confirmed", async () => {
    roleScopes = {
      org_admin: ["platform.members.write"],
      sales_head: ["sales.price.read"],
    };
    sodRules = [
      rule(
        {
          reason: "công ty nhỏ",
          granted_by: "u-9",
          granted_at: "2026-12-01T00:00:00Z",
          confirmed_by: "u-8",
          confirmed_at: "2026-12-02T00:00:00Z",
        },
        true,
      ),
    ];
    show();
    await row("Hùng IT");
    await waitFor(() =>
      expect(
        screen.getByRole("combobox", { name: `${DWA} của Hùng IT` }),
      ).toBeTruthy(),
    );

    const head = option(
      await openOptions(`${DWA} của Hùng IT`),
      "Trưởng bộ phận Sales",
    );
    expect(head.className).not.toContain("ant-select-item-option-disabled");
  });
});

// This repository ships no context; the shell is tested with two invented ones.
vi.mock("../../lib/nav/registry", () => import("../../lib/testing/sample-nav"));
