"use client";

import { Checkbox, Flex, Select, Tooltip, Typography } from "antd";
import type {
  AdminPermissionSet,
  AdminRole,
  AdminSodRule,
} from "@dw/contracts";
import { NAV } from "../../lib/nav/registry";
import { isNavGroup, type NavEntry } from "../../lib/nav/types";
import { roleLabel } from "../../lib/nav/roles";

/**
 * What an admin picks for one person: one role per DW, or none;
 * "Quản trị hệ thống" yes or no. "Nhân viên" is implied by every role on the
 * server and never picked; permission sets are picked on the person's row.
 * The server still decides everything: this only composes the role keys a
 * grant sends.
 */
export interface RolePicks {
  /** The chosen option per DW (`dwOptions`' value: the role keys it grants,
   * joined by `PICK_SEPARATOR`), keyed by the DW's `prefix`; null for none. */
  dw: Record<string, string | null>;
  admin: boolean;
}

/**
 * A DW whose role an admin picks: a context's nav group names it, or the
 * contexts of one flow family (`context.flow.family`) together, whose people
 * work every flow of it. `prefixes` are the member contexts' role-key
 * prefixes; `prefix`, the first of them, keys the select.
 */
export interface DwGroup {
  prefix: string;
  product: string;
  prefixes: string[];
}

/** Joins the role keys one option grants: a role key never holds a comma. */
export const PICK_SEPARATOR = ",";

/** The role keys an option (`dwOptions`' value) grants. */
export function pickKeys(value: string): string[] {
  return value.split(PICK_SEPARATOR);
}

/** The role "Quản trị hệ thống" grants (`roleLabel`). */
export const ADMIN_ROLE = "org_admin";
/** "Nhân viên": implied by every role on the server, sent alone for none. */
export const EMPLOYEE_ROLE = "member";
export const ADMIN_ONLY_BY_PLATFORM_ADMIN =
  "Chỉ Quản trị toàn quyền mới giao hoặc bỏ vai Quản trị hệ thống.";

/**
 * Every DW a context's nav group declares (`context.roleKeyPrefix`), in the
 * order the bar shows them: the registry is the one place contexts plug in,
 * so a new DW gets its select without this file changing. The contexts of
 * one flow family are one DW, titled by the product the family declares
 * (`flow.familyProduct`).
 */
export function dwGroups(nav: NavEntry[] = NAV): DwGroup[] {
  const found: DwGroup[] = [];
  const families = new Map<string, DwGroup>();
  const walk = (entries: NavEntry[]) => {
    for (const entry of entries) {
      if (!isNavGroup(entry)) continue;
      const context = entry.context;
      const flow = context?.flow;
      const joined = flow ? families.get(flow.family) : undefined;
      if (context && joined) {
        // Flows that share a prefix (two flows of one team) add nothing.
        if (!joined.prefixes.includes(context.roleKeyPrefix))
          joined.prefixes.push(context.roleKeyPrefix);
      } else if (context) {
        const group: DwGroup = {
          prefix: context.roleKeyPrefix,
          product: flow ? flow.familyProduct : context.product,
          prefixes: [context.roleKeyPrefix],
        };
        found.push(group);
        if (flow) families.set(flow.family, group);
      }
      walk(entry.items);
    }
  };
  walk(nav);
  return found;
}

/**
 * The roles a DW's select offers: the catalogue's assignable ones. For a
 * family, a role every member context has by the same suffix
 * (`<prefix><suffix>`), offered once under the first context's label; picking
 * it grants that role in every member context.
 */
export function dwOptions(
  catalog: readonly AdminRole[],
  group: DwGroup,
): { value: string; label: string }[] {
  const offered = new Set(
    catalog
      .filter((role) => role.assignable && !role.administrative)
      .map((role) => role.key),
  );
  const [first = group.prefix, ...others] = group.prefixes;
  return catalog
    .filter((role) => offered.has(role.key) && role.key.startsWith(first))
    .map((role) => ({
      role,
      keys: [role.key, ...others.map((p) => p + role.key.slice(first.length))],
    }))
    .filter(({ keys }) => keys.every((key) => offered.has(key)))
    .map(({ role, keys }) => ({
      value: keys.join(PICK_SEPARATOR),
      label: roleLabel(role.key, role.name),
    }));
}

/**
 * The separation-of-duties rule a person holding these roles and sets would
 * break, read as the database reads it (`platform.sod_rule_broken` and
 * `sod_violation`): a scope of each side held, and no confirmed waiver of a
 * waivable rule. The rules, the roles' scopes and the sets' scopes all come
 * from the API; this only lets the picker disable an option with the rule's
 * own sentence. The database refuses the grant whatever this answers (it
 * also counts permission sets given for a time, which this screen does not
 * read).
 */
export function brokenRule(
  roleKeys: readonly string[],
  permissionSetKeys: readonly string[],
  catalog: readonly AdminRole[],
  sets: readonly AdminPermissionSet[],
  rules: readonly AdminSodRule[],
): AdminSodRule | null {
  const held = new Set([
    ...catalog
      .filter((role) => roleKeys.includes(role.key))
      .flatMap((role) => role.scopes),
    ...sets
      .filter((set) => permissionSetKeys.includes(set.key))
      .flatMap((set) => set.scopes),
  ]);
  return (
    rules.find(
      (rule) =>
        rule.left_scopes.some((scope) => held.has(scope)) &&
        rule.right_scopes.some((scope) => held.has(scope)) &&
        !(rule.waivable && rule.waiver?.confirmed_at),
    ) ?? null
  );
}

/**
 * A person's held role keys read as picks, and every key the picks do not
 * show (a role no longer offered, such as "Nhân viên"; a second role in one
 * DW; `platform_admin`). Those are `kept`: sent back unchanged on a save,
 * never dropped by one. Holding a family's role in any member context shows
 * its option, so a save gives it in every one.
 */
export function readPicks(
  held: readonly string[],
  catalog: readonly AdminRole[],
  groups: readonly DwGroup[],
): { picks: RolePicks; kept: string[] } {
  const shown = new Set<string>();
  const dw: Record<string, string | null> = {};
  for (const group of groups) {
    const options = dwOptions(catalog, group).map((option) => option.value);
    const chosen = held
      .map((key) => options.find((value) => pickKeys(value).includes(key)))
      .find((value) => value !== undefined);
    dw[group.prefix] = chosen ?? null;
    if (chosen) for (const key of pickKeys(chosen)) shown.add(key);
  }
  const admin = held.includes(ADMIN_ROLE);
  if (admin) shown.add(ADMIN_ROLE);
  return {
    picks: { dw, admin },
    kept: [...new Set(held.filter((key) => !shown.has(key)))],
  };
}

/**
 * The role keys a grant sends: the picks, then every kept key. With none of
 * them, "Nhân viên" alone: a person with no DW role and no admin role is an
 * employee (who may hold permission sets, such as a director deciding the
 * last tier of an approval), and a membership holds at least one role (the
 * server refuses an empty list).
 */
export function composeRoleKeys(
  picks: RolePicks,
  kept: readonly string[] = [],
): string[] {
  const chosen = Object.values(picks.dw).flatMap((value) =>
    value === null ? [] : pickKeys(value),
  );
  const keys = [
    ...new Set([...chosen, ...(picks.admin ? [ADMIN_ROLE] : []), ...kept]),
  ];
  return keys.length > 0 ? keys : [EMPLOYEE_ROLE];
}

export function emptyPicks(groups: readonly DwGroup[]): RolePicks {
  return {
    dw: Object.fromEntries(groups.map((group) => [group.prefix, null])),
    admin: false,
  };
}

const NONE = "";

/**
 * One select per DW, each with "Không", and the "Quản trị hệ thống"
 * checkbox. Only a platform admin may tick or clear it (the server's
 * `forbid_escalation`); anyone else sees it disabled with that reason.
 */
export function RolePicker({
  idPrefix,
  value,
  onChange,
  catalog,
  groups,
  canGrantAdmin,
  disabled = false,
  personName,
  forbidden = {},
}: {
  idPrefix: string;
  value: RolePicks;
  onChange: (next: RolePicks) => void;
  catalog: readonly AdminRole[];
  groups: readonly DwGroup[];
  canGrantAdmin: boolean;
  disabled?: boolean;
  /** Named in each control's label on a row of several people. */
  personName?: string;
  /** Role keys this person may not be given, each with the rule's sentence
   * (`brokenRule`): offered disabled, the reason written under the name. */
  forbidden?: Readonly<Record<string, string>>;
}) {
  const of = personName ? ` của ${personName}` : "";
  const adminLock = canGrantAdmin ? null : ADMIN_ONLY_BY_PLATFORM_ADMIN;
  return (
    <Flex wrap gap="small" align="end">
      {groups.map((group) => {
        const id = `${idPrefix}-${group.prefix}`;
        return (
          <Flex vertical gap={4} key={group.prefix}>
            <label htmlFor={id}>{group.product}</label>
            <Select
              id={id}
              aria-label={`${group.product}${of}`}
              className="w-52"
              disabled={disabled}
              value={value.dw[group.prefix] ?? NONE}
              onChange={(key: string) =>
                onChange({
                  ...value,
                  dw: { ...value.dw, [group.prefix]: key || null },
                })
              }
              options={[
                { value: NONE, label: "Không" },
                ...dwOptions(catalog, group).map((option) => {
                  const why = forbidden[option.value];
                  return why
                    ? {
                        ...option,
                        disabled: true,
                        title: why,
                        label: (
                          <Flex vertical>
                            <span>{option.label}</span>
                            <Typography.Text className="whitespace-normal">
                              {why}
                            </Typography.Text>
                          </Flex>
                        ),
                      }
                    : option;
                }),
              ]}
            />
          </Flex>
        );
      })}
      <Tooltip title={disabled ? null : adminLock}>
        <span className="inline-block pb-1">
          <Checkbox
            aria-label={`Quản trị hệ thống${of}`}
            checked={value.admin}
            disabled={disabled || adminLock !== null}
            onChange={(e) => onChange({ ...value, admin: e.target.checked })}
          >
            Quản trị hệ thống
          </Checkbox>
        </span>
      </Tooltip>
    </Flex>
  );
}
