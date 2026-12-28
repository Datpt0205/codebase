"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import {
  Alert,
  App,
  Button,
  Card,
  Checkbox,
  Flex,
  Tag,
  Tooltip,
  Typography,
  theme,
} from "antd";
import {
  DeleteOutlined,
  SafetyCertificateOutlined,
  SaveOutlined,
  UserAddOutlined,
} from "@ant-design/icons";
import type { PlatformUserRef, WorkspaceMember } from "@dw/api-client";
import type {
  AdminPermissionSet,
  AdminRole,
  AdminSodRule,
} from "@dw/contracts";
import { OFFLINE_REASON, RegionState, useOnline } from "@dw/ui";
import { apiClient } from "../../lib/session";
import { useAuth } from "../../lib/auth/auth-context";
import { errorMessage } from "../../lib/error-message";
import { useIdempotencyKeys } from "../../lib/idempotency";
import { roleLabel } from "../../lib/nav/roles";
import { EmailPicker } from "../email-picker";
import { LoadError } from "../load-error";
import {
  brokenRule,
  composeRoleKeys,
  dwGroups,
  dwOptions,
  EMPLOYEE_ROLE,
  emptyPicks,
  readPicks,
  RolePicker,
  type RolePicks,
} from "./role-picker";
import {
  AddPersonButton,
  SignInActions,
  TemporaryPasswordDialog,
  useLoginAccounts,
  type ShownPassword,
} from "./sign-in-accounts";

// Until the tenant's role catalog has loaded (or when it cannot be read): the
// platform's own administrative roles. Once it loads, which roles are
// administrative is the catalog's `administrative`, the rule the API
// enforces; which ones a picker offers is its `assignable`.
const ADMIN_GRANTABLE_ROLES = ["org_admin", "platform_admin"];
// One sentence for an administrator's row: its removal and its sign-in are
// locked, and the row writes it out once. Its work roles are not:
// the server keeps every administrative role held, and the picker's
// "Quản trị hệ thống" box says who may change that one.
const ADMIN_ROW =
  "Chỉ Quản trị toàn quyền mới gỡ hoặc đổi đăng nhập của một quản trị viên.";
const OWN_SIGN_IN = "Bạn không tự khóa đăng nhập của chính mình được.";
// The revoke rail: the server refuses each of these the same way.
const OWN_REMOVAL = "Bạn không tự gỡ mình khỏi không gian làm việc được.";
const SERVICE_ROW =
  "Tài khoản dịch vụ: việc tự động (như DW đọc thư) chạy bằng tài khoản này, gỡ ra là việc đó dừng. Chỉ Quản trị toàn quyền gỡ hoặc đổi vai được; muốn tạm dừng DW1, dùng nút Tạm dừng DW1.";

export function MembersManager() {
  const { active, roles, principalId } = useAuth();
  const { message, modal } = App.useApp();
  const keys = useIdempotencyKeys();
  const { token } = theme.useToken();
  const online = useOnline();
  const workspaceId = active?.workspaceId ?? null;
  // Only the platform_admin ROLE may mint an admin role — the grant handler's
  // _forbid_escalation lets exactly that role through and refuses everyone else,
  // so the UI offers the admin options to the same set and no one it would 403.
  const canGrantAdmin = roles.includes("platform_admin");
  const [roleCatalog, setRoleCatalog] = useState<AdminRole[] | null>(null);
  const [catalogError, setCatalogError] = useState<string | null>(null);
  const groups = useMemo(() => dwGroups(), []);
  const catalog = roleCatalog ?? [];
  const roleName = (key: string) =>
    roleLabel(key, roleCatalog?.find((r) => r.key === key)?.name);
  // Until the catalog loads, the platform's own administrative roles.
  const administrativeRoles = useMemo(
    () =>
      new Set(
        roleCatalog
          ? roleCatalog.filter((r) => r.administrative).map((r) => r.key)
          : ADMIN_GRANTABLE_ROLES,
      ),
    [roleCatalog],
  );
  const accounts = useLoginAccounts();
  const [shownPassword, setShownPassword] = useState<ShownPassword | null>(
    null,
  );

  const [members, setMembers] = useState<WorkspaceMember[] | null>(null);
  const [candidates, setCandidates] = useState<PlatformUserRef[]>([]);
  // The picker is a convenience (the email box works without it), so a load
  // failure shows a small note here rather than being swallowed silently.
  const [candidatesError, setCandidatesError] = useState<string | null>(null);
  const [permissionSets, setPermissionSets] = useState<AdminPermissionSet[]>(
    [],
  );
  const [email, setEmail] = useState("");
  const [grantPicks, setGrantPicks] = useState<RolePicks>(() =>
    emptyPicks(dwGroups()),
  );
  // The separation-of-duties rules, read so a picker can disable a role
  // the server would refuse (`brokenRule`); without them it offers all and
  // the server's sentence says why on refusal.
  const [sodRules, setSodRules] = useState<AdminSodRule[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [loadError, setLoadError] = useState<unknown>(null);
  // A refusal of one row's action, drawn under that row: the list is long,
  // and an error at the top of the card is one nobody scrolled up to see
  // (UAT).
  const [rowErrors, setRowErrors] = useState<Record<string, string>>({});
  const rowError = (userId: string, text: string | null) =>
    setRowErrors((prev) => {
      const next = { ...prev };
      if (text === null) delete next[userId];
      else next[userId] = text;
      return next;
    });
  // Per-row role edits, keyed by user id; a row falls back to its stored
  // roles until it is touched.
  const [roleEdits, setRoleEdits] = useState<Record<string, RolePicks>>({});
  const [savingId, setSavingId] = useState<string | null>(null);
  // Per-row permission-set edits, keyed by user id.
  const [setEdits, setSetEdits] = useState<Record<string, string[]>>({});
  const [savingSetsId, setSavingSetsId] = useState<string | null>(null);
  // Permission sets are the exception, not the rule, so the editor stays folded
  // per member and opens only when an admin asks for it. One open at a time.
  const [expandedSetsId, setExpandedSetsId] = useState<string | null>(null);

  // Re-read the pick list on its own so it can refresh when the picker opens:
  // somebody who signs in after this page loaded must appear without a reload.
  const loadCandidates = useCallback(async () => {
    try {
      setCandidates(await apiClient().listGrantCandidates());
      setCandidatesError(null);
    } catch (e) {
      setCandidates([]);
      setCandidatesError(`${errorMessage(e)} Gõ email để cấp trực tiếp.`);
    }
  }, []);

  const refresh = useCallback(async () => {
    try {
      setMembers(await apiClient().listWorkspaceMembers());
      setLoadError(null);
      // Clear pending per-row edits so freshly loaded members show stored state.
      setSetEdits({});
      setRoleEdits({});
      await loadCandidates();
      // The permission-set catalog is optional decoration; a failure here must
      // not blank the roster.
      try {
        setPermissionSets(await apiClient().listPermissionSets());
      } catch {
        setPermissionSets([]);
      }
      try {
        setSodRules(await apiClient().listSeparationOfDuties());
      } catch {
        setSodRules([]);
      }
      // So is the role catalog: without it nothing can be picked, which
      // the screen says; the roster still shows.
      try {
        setRoleCatalog(await apiClient().listAdminRoles());
        setCatalogError(null);
      } catch (e) {
        setRoleCatalog(null);
        setCatalogError(
          `Không đọc được danh sách vai: ${errorMessage(e)} Chưa cấp hoặc đổi vai được.`,
        );
      }
    } catch (e) {
      // The rows already shown stay: an empty list would read as "nobody".
      setLoadError(e);
    }
  }, [loadCandidates]);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  const grantKeys = composeRoleKeys(grantPicks);
  const grantBlocked = !online
    ? OFFLINE_REASON
    : !roleCatalog
      ? "Chưa đọc được danh sách vai."
      : email.trim()
        ? null
        : "Chọn hoặc gõ email.";

  async function grant() {
    if (!workspaceId || grantBlocked) return;
    setBusy(true);
    setError(null);
    const input = { email: email.trim(), workspaceId, roleKeys: grantKeys };
    try {
      await apiClient().grantMember(input, keys.keyFor("grant", input));
      keys.settle("grant");
      message.success(`Đã cấp quyền cho ${email.trim()}.`);
      setEmail("");
      setGrantPicks(emptyPicks(groups));
      await refresh();
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  }

  // A grant replaces the person's roles in this workspace with exactly the
  // keys sent. So a row edits what the picker shows, and a save sends back,
  // untouched, every role it does not show (`readPicks`'s kept: "Nhân viên"
  // or another role no longer offered, a second role in one DW).
  const stored = (m: WorkspaceMember) =>
    readPicks(m.role_keys, catalog, groups);
  const keptRoles = (m: WorkspaceMember) => stored(m).kept;
  const shownPicks = (m: WorkspaceMember) =>
    roleEdits[m.user_id] ?? stored(m).picks;
  const composed = (m: WorkspaceMember) =>
    composeRoleKeys(shownPicks(m), keptRoles(m));
  // "Nhân viên" is the base every role includes: kept on a save,
  // never shown as a role kept from before.
  const keptShown = (m: WorkspaceMember) =>
    keptRoles(m).filter((k) => k !== EMPLOYEE_ROLE);

  /** Each DW role this row may not be given, with the rule's sentence: the
   * row's other picks kept, the option in its DW's place. */
  function forbiddenRoles(m: WorkspaceMember): Record<string, string> {
    const picks = shownPicks(m);
    const forbidden: Record<string, string> = {};
    for (const group of groups)
      for (const { value } of dwOptions(catalog, group)) {
        const keys = composeRoleKeys(
          { ...picks, dw: { ...picks.dw, [group.prefix]: value } },
          keptRoles(m),
        );
        const rule = brokenRule(
          keys,
          m.permission_set_keys,
          catalog,
          permissionSets,
          sodRules,
        );
        if (rule) forbidden[value] = rule.description;
      }
    return forbidden;
  }

  /** Why this row's roles are not this admin's to change: a service
   * account's, to anyone but a platform admin (the server refuses it). An
   * administrator's work roles are anyone's with the scope; the server keeps
   * their administrative role as held. */
  function roleLock(m: WorkspaceMember): string | null {
    return !canGrantAdmin && m.service ? SERVICE_ROW : null;
  }

  /** Why this administrator is not this admin's to remove or sign in for. */
  function adminLock(m: WorkspaceMember): string | null {
    return !canGrantAdmin && m.role_keys.some((k) => administrativeRoles.has(k))
      ? ADMIN_ROW
      : null;
  }

  /** Why this row is not this admin's to remove from the workspace. */
  function removeLock(m: WorkspaceMember): string | null {
    return m.user_id === principalId
      ? OWN_REMOVAL
      : (roleLock(m) ?? adminLock(m));
  }

  function saveBlocked(m: WorkspaceMember): string | null {
    if (!m.email) return "Người này chưa có email.";
    const lock = roleLock(m);
    if (lock) return lock;
    if (!online) return OFFLINE_REASON;
    const next = composed(m);
    if (
      next.length === m.role_keys.length &&
      next.every((k) => m.role_keys.includes(k))
    )
      return "Chưa đổi vai nào.";
    return null;
  }

  // Department is passed back so a role change does not reset it.
  async function saveRole(m: WorkspaceMember) {
    if (!workspaceId || !m.email || saveBlocked(m)) return;
    setSavingId(m.user_id);
    rowError(m.user_id, null);
    const input = {
      email: m.email,
      workspaceId,
      roleKeys: composed(m),
      department: m.department,
    };
    const action = `role/${m.user_id}`;
    try {
      await apiClient().grantMember(input, keys.keyFor(action, input));
      keys.settle(action);
      message.success(`Đã lưu vai của ${m.display_name}.`);
      await refresh();
    } catch (e) {
      rowError(m.user_id, errorMessage(e));
    } finally {
      setSavingId(null);
    }
  }

  function checkedSets(m: WorkspaceMember): string[] {
    return setEdits[m.user_id] ?? m.permission_set_keys;
  }

  async function savePermissionSets(m: WorkspaceMember) {
    setSavingSetsId(m.user_id);
    rowError(m.user_id, null);
    try {
      await apiClient().setMemberPermissionSets(m.user_id, checkedSets(m));
      message.success(`Đã lưu bộ quyền của ${m.display_name}.`);
      await refresh();
    } catch (e) {
      rowError(m.user_id, errorMessage(e));
    } finally {
      setSavingSetsId(null);
    }
  }

  function revoke(m: WorkspaceMember) {
    if (!workspaceId) return;
    modal.confirm({
      title: `Gỡ ${m.display_name} khỏi không gian làm việc?`,
      content: "Người này sẽ mất mọi vai trong không gian làm việc hiện tại.",
      okText: "Gỡ",
      okButtonProps: { danger: true },
      cancelText: "Hủy",
      autoFocusButton: "cancel",
      onOk: async () => {
        rowError(m.user_id, null);
        const action = `revoke/${m.user_id}`;
        try {
          await apiClient().revokeMember(
            m.user_id,
            workspaceId,
            keys.keyFor(action, { workspaceId }),
          );
          keys.settle(action);
          message.success(`Đã gỡ ${m.display_name} khỏi không gian làm việc.`);
          await refresh();
        } catch (e) {
          rowError(m.user_id, errorMessage(e));
        }
      },
    });
  }

  return (
    <Card title="Thành viên">
      <Flex vertical gap="middle">
        <Typography.Text type="secondary">
          Cấp quyền cho người đã đăng nhập ít nhất một lần. Người chưa có tài
          khoản: bấm “Thêm người” để tạo tài khoản đăng nhập kèm vai.
        </Typography.Text>
        <Flex wrap align="end" gap="small">
          <Flex vertical gap={4} className="min-w-[12rem] flex-1">
            <label htmlFor="grant-email">Email</label>
            <EmailPicker
              id="grant-email"
              value={email}
              onChange={setEmail}
              onOpen={() => void loadCandidates()}
              options={candidates.map((c) => ({
                email: c.email ?? "",
                display_name: c.display_name,
              }))}
              placeholder="Chọn hoặc gõ email…"
            />
            {candidatesError && (
              <Typography.Text type="secondary" className="text-xs">
                {candidatesError}
              </Typography.Text>
            )}
          </Flex>
          <RolePicker
            idPrefix="grant"
            value={grantPicks}
            onChange={setGrantPicks}
            catalog={catalog}
            groups={groups}
            canGrantAdmin={canGrantAdmin}
          />
          <Tooltip title={grantBlocked}>
            <span className="inline-block">
              <Button
                type="primary"
                icon={<UserAddOutlined aria-hidden />}
                loading={busy}
                disabled={grantBlocked !== null}
                onClick={() => void grant()}
              >
                Cấp quyền
              </Button>
            </span>
          </Tooltip>
          <AddPersonButton
            workspaceId={workspaceId}
            catalog={catalog}
            groups={groups}
            canGrantAdmin={canGrantAdmin}
            disabledReason={
              accounts.state.kind === "unavailable"
                ? accounts.state.reason
                : online
                  ? null
                  : OFFLINE_REASON
            }
            onCreated={(shown) => {
              setShownPassword(shown);
              void refresh();
              void accounts.reload();
            }}
          />
        </Flex>
        <TemporaryPasswordDialog
          shown={shownPassword}
          onClose={() => setShownPassword(null)}
        />

        {catalogError && <Alert type="warning" showIcon title={catalogError} />}
        {error && <Alert type="error" showIcon title={error} />}

        {loadError != null && (
          <LoadError error={loadError} onRetry={() => void refresh()} compact />
        )}
        {members === null ? (
          loadError == null && <RegionState kind="loading" compact />
        ) : members.length === 0 ? (
          <RegionState kind="empty" compact title="Chưa có thành viên" />
        ) : (
          <ul className="m-0 list-none p-0">
            {members.map((m) => {
              return (
                <li
                  key={m.user_id}
                  className="py-2.5"
                  style={{
                    borderBottom: `1px solid ${token.colorBorderSecondary}`,
                  }}
                >
                  <Flex wrap justify="space-between" align="center" gap="small">
                    <div className="min-w-0">
                      <Typography.Text strong ellipsis className="block">
                        {m.display_name}
                        {m.service ? (
                          <Tag className="ms-2">Tài khoản dịch vụ</Tag>
                        ) : null}
                      </Typography.Text>
                      <Typography.Text type="secondary" className="text-xs">
                        {m.email ?? "—"} · {m.department}
                      </Typography.Text>
                    </div>
                    <Flex align="end" gap="small" wrap className="max-w-full">
                      <RolePicker
                        idPrefix={`role-${m.user_id}`}
                        personName={m.display_name}
                        value={shownPicks(m)}
                        onChange={(next) =>
                          setRoleEdits((prev) => ({
                            ...prev,
                            [m.user_id]: next,
                          }))
                        }
                        catalog={catalog}
                        groups={groups}
                        canGrantAdmin={canGrantAdmin}
                        disabled={roleLock(m) !== null}
                        forbidden={forbiddenRoles(m)}
                      />
                      <Tooltip title={saveBlocked(m)}>
                        <span className="inline-block">
                          <Button
                            icon={<SaveOutlined aria-hidden />}
                            loading={savingId === m.user_id}
                            disabled={saveBlocked(m) !== null}
                            onClick={() => void saveRole(m)}
                          >
                            Lưu
                          </Button>
                        </span>
                      </Tooltip>
                      <Tooltip
                        title={
                          removeLock(m) ?? (online ? null : OFFLINE_REASON)
                        }
                      >
                        <span className="inline-block">
                          <Button
                            type="text"
                            danger
                            icon={<DeleteOutlined aria-hidden />}
                            aria-label={`Gỡ ${m.display_name}`}
                            disabled={removeLock(m) !== null || !online}
                            onClick={() => revoke(m)}
                          />
                        </span>
                      </Tooltip>
                    </Flex>
                  </Flex>

                  {/* Roles the picker does not show are kept on a save, and
                      shown on a line of their own, so the row's buttons stay
                      in line: a role no longer offered, a second role in one
                      DW, platform_admin. */}
                  {keptShown(m).length > 0 && (
                    <Flex wrap gap={4} align="center" className="mt-1">
                      <Typography.Text>Giữ nguyên khi lưu:</Typography.Text>
                      {keptShown(m).map((k) => (
                        <Tag key={k}>{roleName(k)}</Tag>
                      ))}
                    </Flex>
                  )}
                  {removeLock(m) ? (
                    <Typography.Text className="mt-1 block">
                      {removeLock(m)}
                    </Typography.Text>
                  ) : null}
                  {rowErrors[m.user_id] ? (
                    <Alert
                      type="error"
                      showIcon
                      className="!mt-1.5"
                      title={rowErrors[m.user_id]}
                      closable
                      onClose={() => rowError(m.user_id, null)}
                    />
                  ) : null}
                  {/* Nobody signs in as a service account: nothing to reset or lock. */}
                  {m.service ? null : (
                    <div className="mt-1.5">
                      <SignInActions
                        userId={m.user_id}
                        name={m.display_name}
                        email={m.email}
                        accounts={accounts.state}
                        blockedReason={adminLock(m)}
                        lockBlockedReason={
                          m.user_id === principalId ? OWN_SIGN_IN : null
                        }
                        onChanged={accounts.reload}
                        onPassword={setShownPassword}
                        onError={(text) => rowError(m.user_id, text)}
                      />
                    </div>
                  )}

                  {permissionSets.length > 0 && (
                    <div className="mt-1.5">
                      <Button
                        type="link"
                        size="small"
                        className="!px-0"
                        icon={<SafetyCertificateOutlined aria-hidden />}
                        aria-expanded={expandedSetsId === m.user_id}
                        onClick={() =>
                          setExpandedSetsId(
                            expandedSetsId === m.user_id ? null : m.user_id,
                          )
                        }
                      >
                        Quyền thêm
                        {checkedSets(m).length > 0 && (
                          <Tag className="!ms-1">{checkedSets(m).length}</Tag>
                        )}
                      </Button>
                      {expandedSetsId === m.user_id && (
                        <Flex vertical gap="small" className="mt-2">
                          <Checkbox.Group
                            value={checkedSets(m)}
                            onChange={(next) =>
                              setSetEdits((prev) => ({
                                ...prev,
                                [m.user_id]: next as string[],
                              }))
                            }
                            options={permissionSets.map((ps) => ({
                              value: ps.key,
                              label: ps.name,
                              title: ps.scopes.join(", "),
                            }))}
                          />
                          <div>
                            <Tooltip title={online ? null : OFFLINE_REASON}>
                              <span className="inline-block">
                                <Button
                                  size="small"
                                  icon={<SaveOutlined aria-hidden />}
                                  loading={savingSetsId === m.user_id}
                                  disabled={!online}
                                  onClick={() => void savePermissionSets(m)}
                                >
                                  Lưu bộ quyền
                                </Button>
                              </span>
                            </Tooltip>
                          </div>
                        </Flex>
                      )}
                    </div>
                  )}
                </li>
              );
            })}
          </ul>
        )}
      </Flex>
    </Card>
  );
}
