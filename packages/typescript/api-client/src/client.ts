import { z } from "zod";
import {
  approvalCandidateSchema,
  approvalNoticeSchema,
  approvalSchema,
  auditEventSchema,
  demoUserSchema,
  devSessionSchema,
  integrationSchema,
  knowledgeDocumentSchema,
  ingestJobSchema,
  memoryItemSchema,
  errorResponseSchema,
  healthResponseSchema,
  readinessResponseSchema,
  runSchema,
  timelineEventSchema,
  workspaceMemberSchema,
  adminWorkspaceSchema,
  adminTenantSchema,
  adminRoleSchema,
  adminPermissionSetSchema,
  memberGrantSchema,
  loginAccountSchema,
  createdLoginAccountSchema,
  temporaryPasswordSchema,
  type LoginAccount,
  type CreatedLoginAccount,
  type TemporaryPassword,
  adminSodRuleSchema,
  stalledEventSchema,
  type StalledEvent,
  mailboxSchema,
  type Mailbox,
  type MailboxSend,
  inboxSchema,
  myWorkSchema,
  type MyWork,
  pushKeySchema,
  type PushKey,
  pushPreferencesSchema,
  type PushPreferences,
  type QuietHours,
  mailSignatureSchema,
  type MailSignature,
  mailSandboxSchema,
  type MailSandbox,
  sandboxMailSchema,
  type SandboxMail,
  hierarchyMemberSchema,
  type AdminWorkspace,
  type AdminTenant,
  type AutonomyLevel,
  type AdminRole,
  type AdminPermissionSet,
  type MemberGrant,
  type AdminSodRule,
  type Inbox,
  type HierarchyMember,
  type Approval,
  type ApprovalCandidate,
  type ApprovalNotice,
  type AuditEvent,
  type DemoUser,
  type DevSessionInfo,
  type ErrorResponse,
  type Integration,
  type KnowledgeDocument,
  type IngestJob,
  type MemoryItem,
  type HealthResponse,
  type ReadinessResponse,
  type Run,
  type TimelineEvent,
  type WorkspaceMember,
  pageSchema,
  pageQueryString,
  type Page,
  type PageParams,
} from "@dw/contracts";
import type { components } from "./generated/platform";

/**
 * Typed API client core. Endpoint methods generated from OpenAPI are layered on
 * top of this transport; hand-written duplicate types are forbidden.
 *
 * SKELETON NOTE: bounded-context methods (tender, work_ops, preparation) were
 * removed with their contexts — new contexts add their methods below, with the
 * zod schema mirrored in @dw/contracts.
 */

/**
 * The error body for a failure the API did not word itself: a proxy's page
 * (Caddy or the CDN answering 502/504 while the API restarts), FastAPI's own
 * 422 (`{"detail": [...]}`), a body that is not JSON at all. Before this, each
 * read `internal` / `HTTP 502`, so a restart looked like a server bug and a
 * refused field named nothing. The code follows the status, the message stays
 * `HTTP <status>` (the web words it by code, `lib/error-message.ts`), and a
 * 422's failing fields are kept in `details.fields`.
 */
export function fallbackErrorBody(
  status: number,
  json: unknown,
): ErrorResponse {
  const details: Record<string, unknown> = {};
  const detail = (json as { detail?: unknown } | null)?.detail;
  if (Array.isArray(detail)) {
    const fields = detail
      .map((item) => (item as { loc?: unknown } | null)?.loc)
      .filter(Array.isArray)
      .map((loc) => loc.filter((part) => part !== "body").join("."))
      .filter((name) => name !== "");
    if (fields.length > 0) details.fields = [...new Set(fields)].join(", ");
  }
  return { code: codeForStatus(status), message: `HTTP ${status}`, details };
}

const CODE_FOR_STATUS: Readonly<Record<number, string>> = {
  400: "validation_failed",
  401: "unauthenticated",
  403: "permission_denied",
  404: "not_found",
  409: "conflict",
  413: "payload_too_large",
  415: "unsupported_media_type",
  422: "validation_failed",
  429: "rate_limited",
  502: "upstream_unavailable",
  503: "upstream_unavailable",
  504: "timeout",
};

function codeForStatus(status: number): string {
  return CODE_FOR_STATUS[status] ?? "internal";
}

export class ApiError extends Error {
  constructor(
    public readonly status: number,
    public readonly body: ErrorResponse,
  ) {
    super(`${body.code}: ${body.message}`);
    this.name = "ApiError";
  }
}

export interface ApiClientOptions {
  baseUrl: string;
  /** Returns the bearer token for the current session, if any. */
  getAccessToken?: () => Promise<string | null> | string | null;
  fetchImpl?: typeof fetch;
}

// ---- platform provisioning (ADR-002) --------------------------------------

const platformPlanSchema = z.object({
  plan_id: z.string(),
  name: z.string(),
  /** Runs a day a company of this plan is allowed; null: no limit. */
  runs_per_day: z.number().int().nullable(),
});

export type PlatformPlan = z.infer<typeof platformPlanSchema>;

const platformTenantSchema = z.object({
  id: z.string(),
  slug: z.string(),
  name: z.string(),
  status: z.string(),
  plan_id: z.string().nullable(),
  workspace_count: z.number(),
  member_count: z.number(),
  created_at: z.string(),
  /** Whether its people may grant support access (ADR 0024). */
  support_access: z.boolean(),
});
export type PlatformTenant = z.infer<typeof platformTenantSchema>;

// The company this deployment's two workers serve.
const servedWorkspaceSchema = z.object({
  tenant_id: z.string(),
  workspace_id: z.string(),
});
export type ServedWorkspace = z.infer<typeof servedWorkspaceSchema>;

const platformOperatorSchema = z.object({
  user_id: z.string(),
  email: z.string().nullable(),
  display_name: z.string(),
  note: z.string().nullable(),
  created_at: z.string(),
});
export type PlatformOperator = z.infer<typeof platformOperatorSchema>;

const userRefSchema = z.object({
  user_id: z.string(),
  email: z.string().nullable(),
  display_name: z.string(),
});
export type PlatformUserRef = z.infer<typeof userRefSchema>;

// Customer-granted support access, the operators' side (ADR 0024).
const supportStaffSchema = z.object({
  user_id: z.string(),
  email: z.string().nullable(),
  display_name: z.string(),
  note: z.string().nullable(),
  added_at: z.string(),
});
export type SupportStaff = z.infer<typeof supportStaffSchema>;

const supportRequestSchema = z.object({
  grant_id: z.string(),
  code: z.string(),
  tenant_id: z.string(),
  tenant_name: z.string(),
  workspace_id: z.string(),
  workspace_name: z.string(),
  resource_type: z.string(),
  resource_label: z.string(),
  scope_set_key: z.string(),
  scope_set_label: z.string(),
  duration_hours: z.number(),
  reason: z.string(),
  requested_at: z.string(),
});
export type SupportRequest = z.infer<typeof supportRequestSchema>;

const assignedSupportGrantSchema = z.object({
  grant_id: z.string(),
  code: z.string(),
  tenant_id: z.string(),
  staff_user_id: z.string(),
  activated_at: z.string(),
  expires_at: z.string(),
});
export type AssignedSupportGrant = z.infer<typeof assignedSupportGrantSchema>;

// The staff member's own side: the grants assigned to them (ADR 0024).
const mySupportGrantSchema = z.object({
  id: z.string(),
  code: z.string(),
  tenant_id: z.string(),
  tenant_name: z.string(),
  workspace_id: z.string(),
  workspace_name: z.string(),
  resource_type: z.string(),
  resource_id: z.string().nullable(),
  resource_label: z.string(),
  scope_set_key: z.string(),
  scope_set_label: z.string(),
  scopes: z.array(z.string()),
  activated_at: z.string().nullable(),
  expires_at: z.string().nullable(),
  revoked_at: z.string().nullable(),
  state: z.string(),
});
export type MySupportGrant = z.infer<typeof mySupportGrantSchema>;

// The customer's side (ADR 0024): the workspace's grants, and the sets a
// grant may carry, named by label only.
const supportGrantSchema = z.object({
  id: z.string(),
  code: z.string(),
  workspace_id: z.string(),
  resource_type: z.string(),
  resource_id: z.string().nullable(),
  resource_label: z.string(),
  scope_set_key: z.string(),
  scope_set_label: z.string(),
  reason: z.string(),
  duration_hours: z.number(),
  status: z.string(),
  state: z.string(),
  requested_by: z.string().nullable(),
  requested_at: z.string(),
  granted_by: z.string().nullable(),
  granted_at: z.string().nullable(),
  rejected_at: z.string().nullable(),
  reject_reason: z.string().nullable(),
  staff_user_id: z.string().nullable(),
  activated_at: z.string().nullable(),
  expires_at: z.string().nullable(),
  revoked_at: z.string().nullable(),
});
export type SupportGrant = z.infer<typeof supportGrantSchema>;

const supportScopeSetSchema = z.object({
  key: z.string(),
  label: z.string(),
  resource_types: z.array(z.string()),
});
export type SupportScopeSet = z.infer<typeof supportScopeSetSchema>;

// A company's export and purge, as the worker lane reports it (ADR-002).
const offboardingStatusSchema = z.object({
  request_id: z.string(),
  tenant_id: z.string(),
  status: z.string(),
  requested_by: z.string(),
  requested_at: z.string(),
  export_key: z.string().nullable(),
  error: z.string().nullable(),
  updated_at: z.string(),
});
export type OffboardingStatus = z.infer<typeof offboardingStatusSchema>;

/** True only when A and B are the same type, both ways. */
type SameType<A, B> = [A] extends [B]
  ? [B] extends [A]
    ? true
    : false
  : false;

type Generated = components["schemas"];

// The hand-kept zod mirror must describe exactly what the route declares:
// if either side drifts, these lines stop compiling instead of a response
// quietly losing a field (zod strips unknown keys) in production. Mutual
// assignability alone misses a new OPTIONAL field — FastAPI leaves any
// field with a default out of `required` — so every object's key set is
// compared too.
const _sodRuleMirrorsTheRoute: [
  SameType<AdminSodRule, Generated["SodRuleView"]>,
  SameType<keyof AdminSodRule, keyof Generated["SodRuleView"]>,
  SameType<
    keyof NonNullable<AdminSodRule["waiver"]>,
    keyof Generated["SodWaiverView"]
  >,
] = [true, true, true];
const _stalledEventMirrorsTheRoute: [
  SameType<StalledEvent, Generated["StalledEventView"]>,
  SameType<keyof StalledEvent, keyof Generated["StalledEventView"]>,
] = [true, true];
const _memberGrantMirrorsTheRoute: [
  SameType<MemberGrant, Generated["MemberGrantView"]>,
  SameType<keyof MemberGrant, keyof Generated["MemberGrantView"]>,
  SameType<keyof MemberGrant["grantee"], keyof Generated["GrantPersonView"]>,
] = [true, true, true];
void _memberGrantMirrorsTheRoute;
void _sodRuleMirrorsTheRoute;
void _stalledEventMirrorsTheRoute;

const _mailboxesMirrorTheRoute: [
  SameType<Mailbox, Generated["MailboxView"]>,
  SameType<keyof Mailbox, keyof Generated["MailboxView"]>,
  SameType<MailboxSend, Generated["MailboxSendView"]>,
  SameType<keyof MailboxSend, keyof Generated["MailboxSendView"]>,
] = [true, true, true, true];
void _mailboxesMirrorTheRoute;

const _inboxMirrorsTheRoute: [
  SameType<Inbox, Generated["InboxView"]>,
  SameType<keyof Inbox, keyof Generated["InboxView"]>,
  SameType<keyof Inbox["items"][number], keyof Generated["NotificationView"]>,
] = [true, true, true];
void _inboxMirrorsTheRoute;

const _pushPreferencesMirrorTheRoute: [
  SameType<PushPreferences, Generated["PushPreferencesView"]>,
  SameType<keyof PushPreferences, keyof Generated["PushPreferencesView"]>,
  SameType<
    keyof PushPreferences["kinds"][number],
    keyof Generated["NotificationKindChoice"]
  >,
  SameType<QuietHours, Generated["QuietHours"]>,
  SameType<keyof QuietHours, keyof Generated["QuietHours"]>,
] = [true, true, true, true, true];
void _pushPreferencesMirrorTheRoute;

const _mailSignatureMirrorsTheRoute: [
  SameType<MailSignature, Generated["MailSignatureView"]>,
  SameType<keyof MailSignature, keyof Generated["MailSignatureView"]>,
] = [true, true];
void _mailSignatureMirrorsTheRoute;

const _mailSandboxMirrorsTheRoute: [
  SameType<MailSandbox, Generated["SandboxView"]>,
  SameType<keyof MailSandbox, keyof Generated["SandboxView"]>,
  SameType<keyof SandboxMail, keyof Generated["SandboxMail"]>,
] = [true, true, true];
void _mailSandboxMirrorsTheRoute;

const _myWorkMirrorsTheRoute: [
  SameType<MyWork, Generated["MyWorkView"]>,
  SameType<keyof MyWork, keyof Generated["MyWorkView"]>,
  SameType<MyWork["items"][number], Generated["MyWorkItemView"]>,
  SameType<keyof MyWork["items"][number], keyof Generated["MyWorkItemView"]>,
] = [true, true, true, true];
void _myWorkMirrorsTheRoute;

const _approvalNoticeMirrorsTheRoute: [
  SameType<ApprovalNotice, Generated["ApprovalNoticeView"]>,
] = [true];
void _approvalNoticeMirrorsTheRoute;

const _approvalHandoverMirrorsTheRoutes: [
  SameType<ApprovalCandidate, Generated["ApprovalCandidateView"]>,
  SameType<
    Approval["hand_over_refusal"],
    Generated["ApprovalView"]["hand_over_refusal"]
  >,
  SameType<keyof Approval, keyof Generated["ApprovalView"]>,
] = [true, true, true];
void _approvalHandoverMirrorsTheRoutes;

const _supportOperatorsMirrorTheRoutes: [
  SameType<SupportStaff, Generated["SupportStaffView"]>,
  SameType<keyof SupportStaff, keyof Generated["SupportStaffView"]>,
  SameType<SupportRequest, Generated["SupportRequestView"]>,
  SameType<keyof SupportRequest, keyof Generated["SupportRequestView"]>,
  SameType<AssignedSupportGrant, Generated["AssignedSupportGrantView"]>,
  SameType<MySupportGrant, Generated["MySupportGrantModel"]>,
  SameType<keyof MySupportGrant, keyof Generated["MySupportGrantModel"]>,
] = [true, true, true, true, true, true, true];
void _supportOperatorsMirrorTheRoutes;

const _supportGrantsMirrorTheRoutes: [
  SameType<SupportGrant, Generated["SupportGrantModel"]>,
  SameType<keyof SupportGrant, keyof Generated["SupportGrantModel"]>,
  SameType<SupportScopeSet, Generated["SupportScopeSetView"]>,
  SameType<keyof SupportScopeSet, keyof Generated["SupportScopeSetView"]>,
  SameType<OffboardingStatus, Generated["OffboardingStatusView"]>,
  SameType<keyof OffboardingStatus, keyof Generated["OffboardingStatusView"]>,
] = [true, true, true, true, true, true];
void _supportGrantsMirrorTheRoutes;

// zod strips a field it does not name, which is how `actor_kind` reached the
// API and never the /audit page: the mirror fails to compile instead.
const _auditEventMirrorsTheRoute: [
  SameType<AuditEvent, Generated["AuditEventView"]>,
  SameType<keyof AuditEvent, keyof Generated["AuditEventView"]>,
] = [true, true];
void _auditEventMirrorsTheRoute;

/** What a worker's chat says as it answers (`dw_agent_runtime.model.streaming`). */
export type ChatStreamEvent =
  | { event: "step"; key: string; title: string }
  | { event: "delta"; text: string }
  | { event: "replace"; text: string };

interface ChatFrame {
  event: string;
  data: string;
}

/**
 * The whole Server-Sent Events frames in ``buffer``, and what is left for the
 * next read: a network chunk ends anywhere, inside a frame included.
 */
export function chatFrames(buffer: string): {
  frames: ChatFrame[];
  rest: string;
} {
  const blocks = buffer.split("\n\n");
  const rest = blocks.pop() ?? "";
  const frames = blocks.flatMap((block) => {
    const event = /^event: (.*)$/m.exec(block)?.[1];
    const data = /^data: (.*)$/m.exec(block)?.[1];
    return event && data !== undefined ? [{ event, data }] : [];
  });
  return { frames, rest };
}

export class ApiClient {
  constructor(private readonly options: ApiClientOptions) {}

  /**
   * A chat turn as it happens, over `fetch`: `EventSource` sends no bearer
   * token. A refusal is a status, raised as `request` raises it. Resolves
   * with the turn the server kept; a replayed `Idempotency-Key` answers that
   * turn at once, as JSON, with no events. A stream that ends with no turn
   * is an error: the turn was not kept.
   */
  async chatStream<T>(
    path: string,
    init: { body: unknown; idempotencyKey: string; signal?: AbortSignal },
    onEvent: (event: ChatStreamEvent) => void,
  ): Promise<T> {
    const fetchImpl = this.options.fetchImpl ?? fetch;
    const headers: Record<string, string> = {
      Accept: "text/event-stream",
      "Content-Type": "application/json",
      "Idempotency-Key": init.idempotencyKey,
    };
    const token = await this.options.getAccessToken?.();
    if (token) headers.Authorization = `Bearer ${token}`;
    const response = await fetchImpl(`${this.options.baseUrl}${path}`, {
      method: "POST",
      headers,
      body: JSON.stringify(init.body),
      signal: init.signal,
    });
    if (!response.ok) {
      const json: unknown = await response.json().catch(() => null);
      const parsedError = errorResponseSchema.safeParse(json);
      throw new ApiError(
        response.status,
        parsedError.success
          ? parsedError.data
          : fallbackErrorBody(response.status, json),
      );
    }
    const type = response.headers.get("content-type") ?? "";
    if (!type.startsWith("text/event-stream") || !response.body) {
      return (await response.json()) as T;
    }
    const reader = response.body
      .pipeThrough(new TextDecoderStream())
      .getReader();
    let buffer = "";
    for (;;) {
      const { value, done } = await reader.read();
      if (done) throw new Error("Không trả lời được lúc này. Hãy hỏi lại.");
      const { frames, rest } = chatFrames(buffer + value);
      buffer = rest;
      for (const frame of frames) {
        const data: unknown = JSON.parse(frame.data);
        if (frame.event === "done") return data as T;
        if (frame.event === "error") {
          throw new Error((data as { message: string }).message);
        }
        onEvent({ event: frame.event, ...(data as object) } as ChatStreamEvent);
      }
    }
  }

  async request<T>(
    method: "GET" | "POST" | "PUT" | "PATCH" | "DELETE",
    path: string,
    schema: z.ZodType<T>,
    init?: { body?: unknown; idempotencyKey?: string; signal?: AbortSignal },
  ): Promise<T> {
    const fetchImpl = this.options.fetchImpl ?? fetch;
    const headers: Record<string, string> = { Accept: "application/json" };

    const token = await this.options.getAccessToken?.();
    if (token) headers.Authorization = `Bearer ${token}`;
    if (init?.body !== undefined) headers["Content-Type"] = "application/json";
    if (init?.idempotencyKey) headers["Idempotency-Key"] = init.idempotencyKey;

    const response = await fetchImpl(`${this.options.baseUrl}${path}`, {
      method,
      headers,
      body: init?.body !== undefined ? JSON.stringify(init.body) : undefined,
      signal: init?.signal,
    });

    const json: unknown = await response.json().catch(() => null);
    if (!response.ok) {
      const parsedError = errorResponseSchema.safeParse(json);
      throw new ApiError(
        response.status,
        parsedError.success
          ? parsedError.data
          : fallbackErrorBody(response.status, json),
      );
    }
    return schema.parse(json);
  }

  /**
   * A call whose success is a file, not JSON.
   *
   * Separate from `request` because that one parses a schema, and a CSV or a
   * PDF has none — the caller wants the bytes and the `Content-Disposition`
   * the server chose. Errors still arrive as JSON and are raised the same way.
   */
  async rawRequest(
    method: "GET" | "POST",
    path: string,
    init?: { body?: unknown; signal?: AbortSignal },
  ): Promise<Response> {
    const fetchImpl = this.options.fetchImpl ?? fetch;
    const headers: Record<string, string> = {};
    const token = await this.options.getAccessToken?.();
    if (token) headers.Authorization = `Bearer ${token}`;
    if (init?.body !== undefined) headers["Content-Type"] = "application/json";
    const response = await fetchImpl(`${this.options.baseUrl}${path}`, {
      method,
      headers,
      body: init?.body !== undefined ? JSON.stringify(init.body) : undefined,
      signal: init?.signal,
    });
    if (response.ok) return response;
    const json: unknown = await response.json().catch(() => null);
    const parsed = errorResponseSchema.safeParse(json);
    throw new ApiError(
      response.status,
      parsed.success ? parsed.data : fallbackErrorBody(response.status, json),
    );
  }

  /**
   * A call whose success has no body. Separate from `request` because that one
   * parses a schema, and 204 has nothing to parse.
   */
  async requestNoContent(
    method: "POST" | "PUT" | "PATCH" | "DELETE",
    path: string,
    init?: { body?: unknown; idempotencyKey?: string; signal?: AbortSignal },
  ): Promise<void> {
    const fetchImpl = this.options.fetchImpl ?? fetch;
    const headers: Record<string, string> = { Accept: "application/json" };
    const token = await this.options.getAccessToken?.();
    if (token) headers.Authorization = `Bearer ${token}`;
    if (init?.body !== undefined) headers["Content-Type"] = "application/json";
    if (init?.idempotencyKey) headers["Idempotency-Key"] = init.idempotencyKey;
    const response = await fetchImpl(`${this.options.baseUrl}${path}`, {
      method,
      headers,
      body: init?.body !== undefined ? JSON.stringify(init.body) : undefined,
      signal: init?.signal,
    });
    if (response.ok || response.status === 204) return;
    const json: unknown = await response.json().catch(() => null);
    const parsed = errorResponseSchema.safeParse(json);
    throw new ApiError(
      response.status,
      parsed.success ? parsed.data : fallbackErrorBody(response.status, json),
    );
  }

  getHealth(): Promise<HealthResponse> {
    return this.request("GET", "/api/v1/health", healthResponseSchema);
  }

  getReadiness(): Promise<ReadinessResponse> {
    return this.request("GET", "/api/v1/ready", readinessResponseSchema);
  }

  // ---- directory ----------------------------------------------------------

  /** The workspace roster, for owner and assignee pickers. */
  listWorkspaceMembers(): Promise<WorkspaceMember[]> {
    return this.request(
      "GET",
      "/api/v1/directory/members",
      z.array(workspaceMemberSchema),
    );
  }

  // ---- admin: membership management --------------------------------------

  /** Grant an existing (signed-in) identity access to a workspace with roles.
   * The key makes a retry grant once. */
  async grantMember(
    input: {
      email: string;
      workspaceId: string;
      roleKeys: string[];
      department?: string;
    },
    idempotencyKey?: string,
  ): Promise<{ userId: string; email: string | null; displayName: string }> {
    const r = await this.request(
      "POST",
      "/api/v1/admin/members",
      z.object({
        user_id: z.string(),
        email: z.string().nullable(),
        display_name: z.string(),
      }),
      {
        body: {
          email: input.email,
          workspace_id: input.workspaceId,
          role_keys: input.roleKeys,
          department: input.department ?? "general",
        },
        idempotencyKey,
      },
    );
    return { userId: r.user_id, email: r.email, displayName: r.display_name };
  }

  /** Signed-in identities not yet in the workspace — the grant email picker. */
  listGrantCandidates(): Promise<PlatformUserRef[]> {
    return this.request(
      "GET",
      "/api/v1/directory/candidates",
      z.array(userRefSchema),
    );
  }

  /** Remove an identity's access to a workspace of the caller's tenant. */
  revokeMember(
    userId: string,
    workspaceId: string,
    idempotencyKey?: string,
  ): Promise<void> {
    return this.requestNoContent(
      "DELETE",
      `/api/v1/admin/members/${userId}?workspace_id=${workspaceId}`,
      { idempotencyKey },
    );
  }

  // ---- admin: sign-in accounts ----------------------------------------------
  // 503 `login_accounts_not_configured` on a deployment without Keycloak's
  // `dw-accounts` client. A temporary password is in the answer once; a replay
  // of the same key answers null.

  /** The sign-in accounts this tenant created, and whether each may sign in. */
  listLoginAccounts(): Promise<LoginAccount[]> {
    return this.request(
      "GET",
      "/api/v1/admin/accounts",
      z.array(loginAccountSchema),
    );
  }

  /** Create a person, their role in one workspace and their sign-in account. */
  createMemberAccount(
    input: {
      displayName: string;
      email: string;
      workspaceId: string;
      roleKeys: string[];
    },
    idempotencyKey?: string,
  ): Promise<CreatedLoginAccount> {
    return this.request(
      "POST",
      "/api/v1/admin/accounts",
      createdLoginAccountSchema,
      {
        body: {
          display_name: input.displayName,
          email: input.email,
          memberships: [
            { workspace_id: input.workspaceId, role_keys: input.roleKeys },
          ],
        },
        idempotencyKey,
      },
    );
  }

  /** A new temporary password for a person's sign-in. */
  resetMemberPassword(
    userId: string,
    idempotencyKey?: string,
  ): Promise<TemporaryPassword> {
    return this.request(
      "POST",
      `/api/v1/admin/accounts/${userId}/password-reset`,
      temporaryPasswordSchema,
      { idempotencyKey },
    );
  }

  /** Lock (ending open sessions) or unlock a person's sign-in. */
  setMemberSignIn(
    userId: string,
    enabled: boolean,
    idempotencyKey?: string,
  ): Promise<void> {
    return this.requestNoContent(
      "PUT",
      `/api/v1/admin/accounts/${userId}/enabled`,
      { body: { enabled }, idempotencyKey },
    );
  }

  // ---- admin: workspaces / tenant / roles ---------------------------------

  /** Departments (workspaces) of the caller's tenant. */
  listAdminWorkspaces(): Promise<AdminWorkspace[]> {
    return this.request(
      "GET",
      "/api/v1/admin/workspaces",
      z.array(adminWorkspaceSchema),
    );
  }

  createWorkspace(input: {
    name: string;
    slug: string;
  }): Promise<{ workspace_id: string; slug: string; name: string }> {
    return this.request(
      "POST",
      "/api/v1/admin/workspaces",
      z.object({
        workspace_id: z.string(),
        slug: z.string(),
        name: z.string(),
      }),
      { body: { name: input.name, slug: input.slug } },
    );
  }

  renameWorkspace(
    workspaceId: string,
    name: string,
  ): Promise<{ workspace_id: string; slug: string; name: string }> {
    return this.request(
      "PATCH",
      `/api/v1/admin/workspaces/${workspaceId}`,
      z.object({
        workspace_id: z.string(),
        slug: z.string(),
        name: z.string(),
      }),
      { body: { name } },
    );
  }

  /** Bring an archived workspace back, its members with it. */
  restoreWorkspace(workspaceId: string): Promise<void> {
    return this.requestNoContent(
      "POST",
      `/api/v1/admin/workspaces/${workspaceId}/restore`,
    );
  }

  archiveWorkspace(workspaceId: string): Promise<void> {
    return this.requestNoContent(
      "POST",
      `/api/v1/admin/workspaces/${workspaceId}/archive`,
    );
  }

  /** The caller's tenant, for the settings form. */
  getTenantSettings(): Promise<AdminTenant> {
    return this.request("GET", "/api/v1/admin/tenant", adminTenantSchema);
  }

  updateTenantSettings(input: {
    name?: string;
    timezone?: string;
    locale?: string;
    record_visibility?: "open" | "restricted";
    max_autonomy_level?: AutonomyLevel;
  }): Promise<AdminTenant> {
    return this.request("PATCH", "/api/v1/admin/tenant", adminTenantSchema, {
      body: input,
    });
  }

  /** The tenant's role catalog and the scopes each role grants (read-only). */
  listAdminRoles(): Promise<AdminRole[]> {
    return this.request("GET", "/api/v1/admin/roles", z.array(adminRoleSchema));
  }

  /** The catalog of permission sets an admin can grant to members (read-only). */
  listPermissionSets(): Promise<AdminPermissionSet[]> {
    return this.request(
      "GET",
      "/api/v1/admin/permission-sets",
      z.array(adminPermissionSetSchema),
    );
  }

  /** Replace a member's extra permission sets. 403 if a set exceeds the caller. */
  setMemberPermissionSets(userId: string, keys: string[]): Promise<void> {
    return this.requestNoContent(
      "PUT",
      `/api/v1/admin/members/${userId}/permission-sets`,
      { body: { permission_set_keys: keys } },
    );
  }

  // ---- admin: permission sets for a time ------------------

  /** Every grant of the caller's workspace, newest first. */
  listMemberGrants(): Promise<MemberGrant[]> {
    return this.request(
      "GET",
      "/api/v1/admin/member-grants",
      z.array(memberGrantSchema),
    );
  }

  /** Give a member a permission set from one instant to another. 409
   * `details.rule` when separation of duties refuses it; 422 for a window
   * already over or longer than the platform allows. */
  grantForATime(
    input: {
      userId: string;
      permissionSetKey: string;
      validFrom: string;
      validUntil: string;
      reason: string;
      onBehalfOf: string | null;
    },
    idempotencyKey?: string,
  ): Promise<{ id: string }> {
    return this.request(
      "POST",
      "/api/v1/admin/member-grants",
      z.object({ id: z.string() }),
      {
        body: {
          user_id: input.userId,
          permission_set_key: input.permissionSetKey,
          valid_from: input.validFrom,
          valid_until: input.validUntil,
          reason: input.reason,
          on_behalf_of: input.onBehalfOf,
        },
        idempotencyKey,
      },
    );
  }

  /** End a grant now. 404 when it is already revoked or not this workspace's. */
  revokeMemberGrant(grantId: string, idempotencyKey?: string): Promise<void> {
    return this.requestNoContent(
      "POST",
      `/api/v1/admin/member-grants/${encodeURIComponent(grantId)}/revoke`,
      { idempotencyKey },
    );
  }

  // ---- notifications ---------------------------------------------------------

  /** The caller's own latest notifications and how many are unread. */
  /** Every DW's work waiting on the caller, merged. */
  myWork(signal?: AbortSignal): Promise<MyWork> {
    return this.request("GET", "/api/v1/my-work", myWorkSchema, { signal });
  }

  listNotifications(signal?: AbortSignal): Promise<Inbox> {
    return this.request("GET", "/api/v1/notifications", inboxSchema, {
      signal,
    });
  }

  /** Mark one of the caller's own read. 404 for anyone else's. */
  markNotificationRead(id: string): Promise<void> {
    return this.requestNoContent(
      "POST",
      `/api/v1/notifications/${encodeURIComponent(id)}/read`,
    );
  }

  markAllNotificationsRead(): Promise<void> {
    return this.requestNoContent("POST", "/api/v1/notifications/read-all");
  }

  // ---- web push -------------------------------------------

  /** Whether pushes are on here, and the key the browser subscribes with. */
  pushKey(): Promise<PushKey> {
    return this.request("GET", "/api/v1/push/key", pushKeySchema);
  }

  /** The caller's device, kept (or renewed) for pushes in this workspace. */
  savePushSubscription(subscription: {
    endpoint: string;
    keys: { p256dh: string; auth: string };
  }): Promise<void> {
    return this.requestNoContent("PUT", "/api/v1/push/subscription", {
      body: subscription,
    });
  }

  /** The caller's device at `endpoint`, turned off. */
  deletePushSubscription(endpoint: string): Promise<void> {
    return this.requestNoContent("POST", "/api/v1/push/subscription/delete", {
      body: { endpoint },
    });
  }

  /** Which kinds of notice push for the caller here, and their quiet hours. */
  pushPreferences(): Promise<PushPreferences> {
    return this.request(
      "GET",
      "/api/v1/push/preferences",
      pushPreferencesSchema,
    );
  }

  /** One kind on or off for the caller. 409 for a kind that cannot be
   * turned off, 404 for one no context declares. */
  setPushKind(kind: string, push: boolean): Promise<void> {
    return this.requestNoContent(
      "PUT",
      `/api/v1/push/preferences/kinds/${encodeURIComponent(kind)}`,
      { body: { push } },
    );
  }

  /** The caller's quiet hours, set or replaced. */
  setQuietHours(quiet: QuietHours): Promise<void> {
    return this.requestNoContent("PUT", "/api/v1/push/quiet-hours", {
      body: quiet,
    });
  }

  /** The caller's quiet hours removed. */
  removeQuietHours(): Promise<void> {
    return this.requestNoContent("DELETE", "/api/v1/push/quiet-hours");
  }

  // ---- the mail sandbox's page ------------------------------

  /** Whether this stack has a mail sandbox, and whom a test mail may go to:
   * the members of the caller's own workspace. */
  mailSandbox(): Promise<MailSandbox> {
    return this.request("GET", "/api/v1/test-mail", mailSandboxSchema);
  }

  /** The mails the sandbox holds to ``customer``, newest first. */
  /** The mails a tester may answer, newest first: the caller's own
   * workspace's, to ``customer`` alone when named. */
  mailSandboxReplies(customer?: string): Promise<SandboxMail[]> {
    const query = customer ? `?customer=${encodeURIComponent(customer)}` : "";
    return this.request(
      "GET",
      `/api/v1/test-mail/replies${query}`,
      z.array(sandboxMailSchema),
    );
  }

  /** One mail into the sandbox, as the customer ``mail.from_address``. */
  sendTestMail(mail: {
    from_address: string;
    from_name: string;
    to: string;
    subject: string;
    body: string;
    in_reply_to?: string | null;
    files: File[];
  }): Promise<void> {
    const form = new FormData();
    form.append("from_address", mail.from_address);
    form.append("from_name", mail.from_name);
    form.append("to", mail.to);
    form.append("subject", mail.subject);
    form.append("body", mail.body);
    if (mail.in_reply_to) form.append("in_reply_to", mail.in_reply_to);
    for (const file of mail.files) form.append("files", file, file.name);
    return this.postTestMail("/api/v1/test-mail", form);
  }

  /** A saved mail (``.eml``) into the sandbox as it was
   * written, readdressed to the member ``to`` alone. ``asNew``: "Gửi lại
   * như thư mới", a new Message-ID with its thread headers kept. */
  sendTestEml(
    to: string,
    eml: File,
    asNew = false,
    inReplyTo?: string,
  ): Promise<void> {
    const form = new FormData();
    form.append("to", to);
    form.append("eml", eml, eml.name);
    if (asNew) form.append("as_new", "true");
    if (inReplyTo) form.append("in_reply_to", inReplyTo);
    return this.postTestMail("/api/v1/test-mail/eml", form);
  }

  private async postTestMail(path: string, form: FormData): Promise<void> {
    const fetchImpl = this.options.fetchImpl ?? fetch;
    // No Content-Type header: the browser sets the multipart boundary.
    const headers: Record<string, string> = { Accept: "application/json" };
    const token = await this.options.getAccessToken?.();
    if (token) headers.Authorization = `Bearer ${token}`;
    const response = await fetchImpl(`${this.options.baseUrl}${path}`, {
      method: "POST",
      headers,
      body: form,
    });
    if (response.ok) return;
    const json: unknown = await response.json().catch(() => null);
    const parsed = errorResponseSchema.safeParse(json);
    throw new ApiError(
      response.status,
      parsed.success ? parsed.data : fallbackErrorBody(response.status, json),
    );
  }

  // ---- the caller's mail signature ------------------------

  /** The caller's signature here, and what a sent mail's body is followed by. */
  mailSignature(): Promise<MailSignature> {
    return this.request(
      "GET",
      "/api/v1/me/mail-signature",
      mailSignatureSchema,
    );
  }

  /** The caller's signature, as typed; blank removes it. 422 when it is too
   * long or holds a control character. */
  setMailSignature(signature: string): Promise<MailSignature> {
    return this.request(
      "PUT",
      "/api/v1/me/mail-signature",
      mailSignatureSchema,
      { body: { signature } },
    );
  }

  // ---- admin: separation of duties ------------------------------------------

  /** Every separation-of-duty rule, with this tenant's open waiver of each. */
  listSeparationOfDuties(): Promise<AdminSodRule[]> {
    return this.request(
      "GET",
      "/api/v1/admin/separation-of-duties",
      z.array(adminSodRuleSchema),
    );
  }

  /** Lift a waivable rule for the whole tenant, on the record. 409 if the
   * rule is a floor or already waived. */
  waiveSeparationOfDutiesRule(ruleKey: string, reason: string): Promise<void> {
    return this.requestNoContent(
      "POST",
      `/api/v1/admin/separation-of-duties/${encodeURIComponent(ruleKey)}/waiver`,
      { body: { reason } },
    );
  }

  /** Confirm a waiver another admin proposed; until then it lifts nothing.
   * 409 if the caller proposed it, 404 if none is waiting. */
  confirmSeparationOfDutiesWaiver(
    ruleKey: string,
    reason: string,
  ): Promise<void> {
    return this.requestNoContent(
      "POST",
      `/api/v1/admin/separation-of-duties/${encodeURIComponent(ruleKey)}/waiver/confirm`,
      { body: { reason } },
    );
  }

  /** Close the tenant's waiver, or withdraw one still waiting for
   * confirmation. 409 while members still hold both sides. */
  revokeSeparationOfDutiesWaiver(
    ruleKey: string,
    reason: string,
  ): Promise<void> {
    return this.requestNoContent(
      "POST",
      `/api/v1/admin/separation-of-duties/${encodeURIComponent(ruleKey)}/waiver/revoke`,
      { body: { reason } },
    );
  }

  // ---- admin: background work that stopped --------------------------------

  /** This workspace's background events that spent their attempts. */
  listBackgroundFailures(): Promise<StalledEvent[]> {
    return this.request(
      "GET",
      "/api/v1/admin/background-failures",
      z.array(stalledEventSchema),
    );
  }

  /** Send a stopped event back to the queue, on the record. 404 if this
   * workspace has no such stopped event. */
  retryBackgroundFailure(eventId: string): Promise<void> {
    return this.requestNoContent(
      "POST",
      `/api/v1/admin/background-failures/${encodeURIComponent(eventId)}/retry`,
    );
  }

  // ---- admin: mailboxes ---------------------------------

  /** Each read mailbox of the workspace: inbound and outbound folder, last
   * sends. Needs `platform.members.write`. */
  listAdminMailboxes(): Promise<Mailbox[]> {
    return this.request(
      "GET",
      "/api/v1/admin/mailboxes",
      z.array(mailboxSchema),
    );
  }

  // ---- admin: reporting hierarchy -----------------------------------------

  /** The workspace roster with each member's manager, for the hierarchy editor. */
  listHierarchy(): Promise<HierarchyMember[]> {
    return this.request(
      "GET",
      "/api/v1/admin/hierarchy",
      z.array(hierarchyMemberSchema),
    );
  }

  /** Set (or clear, with null) who a member reports to. Rejected on a cycle. */
  setManager(userId: string, managerUserId: string | null): Promise<void> {
    return this.requestNoContent("PUT", `/api/v1/admin/hierarchy/${userId}`, {
      body: { manager_user_id: managerUserId },
    });
  }

  // ---- first setup: the first operator, with the host's setup code ---------

  /** Whether this deployment waits for its first operator: no operator yet,
   * and a setup code printed on the host (`GET /setup/status`). */
  setupStatus(): Promise<{ needs_setup: boolean }> {
    return this.request(
      "GET",
      "/api/v1/setup/status",
      z.object({ needs_setup: z.boolean() }),
    );
  }

  /** Type the setup code; the caller becomes the first operator, and the
   * first company, named here, is made where none exists. */
  claimSetup(body: components["schemas"]["ClaimSetupRequest"]): Promise<void> {
    return this.requestNoContent("POST", "/api/v1/setup/claim", { body });
  }

  /** No sign-in: the first administrator's account, made with the setup code
   * (which stays, to be claimed once they sign in). */
  setupAccount(
    body: components["schemas"]["FirstAccountRequest"],
  ): Promise<void> {
    return this.requestNoContent("POST", "/api/v1/setup/account", { body });
  }

  // ---- platform provisioning (operator-only) ------------------------------

  listTenants(): Promise<PlatformTenant[]> {
    return this.request(
      "GET",
      "/api/v1/platform/tenants",
      z.array(platformTenantSchema),
    );
  }

  /** The plans a company can be made with, and each one's daily limit. */
  listPlatformPlans(): Promise<PlatformPlan[]> {
    return this.request(
      "GET",
      "/api/v1/platform/plans",
      z.array(platformPlanSchema),
    );
  }

  /** Every signed-in identity — the picker behind the /platform email boxes. */
  listPlatformUsers(): Promise<PlatformUserRef[]> {
    return this.request(
      "GET",
      "/api/v1/platform/users",
      z.array(userRefSchema),
    );
  }

  createTenant(input: { slug: string; name: string; planId: string }): Promise<{
    tenant_id: string;
    workspace_id: string;
    slug: string;
    name: string;
  }> {
    return this.request(
      "POST",
      "/api/v1/platform/tenants",
      z.object({
        tenant_id: z.string(),
        workspace_id: z.string(),
        slug: z.string(),
        name: z.string(),
      }),
      { body: { slug: input.slug, name: input.name, plan_id: input.planId } },
    );
  }

  /** Which company DW serves; null while none is bound. */
  getServedWorkspace(): Promise<ServedWorkspace | null> {
    return this.request(
      "GET",
      "/api/v1/platform/served-workspace",
      servedWorkspaceSchema.nullable(),
    );
  }

  /** DW serves this company's main workspace from now on (the server picks
   * the workspace; the API and the worker restart on it). */
  serveTenant(tenantId: string): Promise<ServedWorkspace> {
    return this.request(
      "PUT",
      "/api/v1/platform/served-workspace",
      servedWorkspaceSchema,
      { body: { tenant_id: tenantId } },
    );
  }

  renameTenant(tenantId: string, name: string): Promise<PlatformTenant> {
    return this.request(
      "PATCH",
      `/api/v1/platform/tenants/${tenantId}`,
      platformTenantSchema,
      { body: { name } },
    );
  }

  setTenantLocked(tenantId: string, locked: boolean): Promise<void> {
    return this.requestNoContent(
      "POST",
      `/api/v1/platform/tenants/${tenantId}/${locked ? "lock" : "unlock"}`,
    );
  }

  /** Let a company grant support access, or not; it opens nothing itself. */
  setSupportAccess(tenantId: string, enabled: boolean): Promise<void> {
    return this.requestNoContent(
      "PUT",
      `/api/v1/platform/tenants/${tenantId}/support-access`,
      { body: { enabled } },
    );
  }

  /** Start a company's export and purge; the worker's lane runs it. */
  startOffboarding(tenantId: string): Promise<OffboardingStatus> {
    return this.request(
      "POST",
      `/api/v1/platform/tenants/${tenantId}/offboard`,
      offboardingStatusSchema,
    );
  }

  offboardingStatus(tenantId: string): Promise<OffboardingStatus> {
    return this.request(
      "GET",
      `/api/v1/platform/tenants/${tenantId}/offboard`,
      offboardingStatusSchema,
    );
  }

  /** The operator's second step, once the status reads `completed`. */
  finalizeOffboarding(tenantId: string): Promise<void> {
    return this.requestNoContent(
      "POST",
      `/api/v1/platform/tenants/${tenantId}/offboard/finalize`,
    );
  }

  assignOrgAdmin(tenantId: string, email: string): Promise<PlatformUserRef> {
    return this.request(
      "POST",
      `/api/v1/platform/tenants/${tenantId}/org-admins`,
      userRefSchema,
      { body: { email } },
    );
  }

  /** The company's org admins, by name. */
  listOrgAdmins(tenantId: string): Promise<PlatformUserRef[]> {
    return this.request(
      "GET",
      `/api/v1/platform/tenants/${tenantId}/org-admins`,
      z.array(userRefSchema),
    );
  }

  /** Take the org admin role away; 409 for the last one of an active company. */
  removeOrgAdmin(tenantId: string, userId: string): Promise<void> {
    return this.requestNoContent(
      "DELETE",
      `/api/v1/platform/tenants/${tenantId}/org-admins/${userId}`,
    );
  }

  listOperators(): Promise<PlatformOperator[]> {
    return this.request(
      "GET",
      "/api/v1/platform/operators",
      z.array(platformOperatorSchema),
    );
  }

  addOperator(email: string, note?: string): Promise<PlatformUserRef> {
    return this.request("POST", "/api/v1/platform/operators", userRefSchema, {
      body: { email, note: note ?? null },
    });
  }

  removeOperator(userId: string): Promise<void> {
    return this.requestNoContent(
      "DELETE",
      `/api/v1/platform/operators/${userId}`,
    );
  }

  listSupportStaff(): Promise<SupportStaff[]> {
    return this.request(
      "GET",
      "/api/v1/platform/support-staff",
      z.array(supportStaffSchema),
    );
  }

  addSupportStaff(email: string, note?: string): Promise<PlatformUserRef> {
    return this.request(
      "POST",
      "/api/v1/platform/support-staff",
      userRefSchema,
      {
        body: { email, note: note ?? null },
      },
    );
  }

  removeSupportStaff(userId: string): Promise<void> {
    return this.requestNoContent(
      "DELETE",
      `/api/v1/platform/support-staff/${userId}`,
    );
  }

  listSupportRequests(): Promise<SupportRequest[]> {
    return this.request(
      "GET",
      "/api/v1/platform/support-requests",
      z.array(supportRequestSchema),
    );
  }

  assignSupportRequest(
    grantId: string,
    staffUserId: string,
  ): Promise<AssignedSupportGrant> {
    return this.request(
      "POST",
      `/api/v1/platform/support-requests/${grantId}/assign`,
      assignedSupportGrantSchema,
      { body: { staff_user_id: staffUserId } },
    );
  }

  /** The grants assigned to the caller, a support staff member, ended
   * within the last 30 days included (`GET /support/my-grants`). */
  listMySupportGrants(): Promise<MySupportGrant[]> {
    return this.request(
      "GET",
      "/api/v1/support/my-grants",
      z.array(mySupportGrantSchema),
    );
  }

  /** The workspace's support grants: every one for a holder of
   * `support.grant`, the caller's own requests for `support.request`. */
  listSupportGrants(): Promise<SupportGrant[]> {
    return this.request(
      "GET",
      "/api/v1/support/grants",
      z.array(supportGrantSchema),
    );
  }

  supportCatalog(): Promise<SupportScopeSet[]> {
    return this.request(
      "GET",
      "/api/v1/support/catalog",
      z.array(supportScopeSetSchema),
    );
  }

  /** Granted at once by a holder of `support.grant`; waits for one otherwise. */
  requestSupportGrant(
    body: {
      scope_set_key: string;
      resource_type: string;
      reason: string;
      duration_hours: number;
    },
    idempotencyKey: string,
  ): Promise<SupportGrant> {
    return this.request("POST", "/api/v1/support/grants", supportGrantSchema, {
      body,
      idempotencyKey,
    });
  }

  approveSupportGrant(
    grantId: string,
    idempotencyKey: string,
  ): Promise<SupportGrant> {
    return this.request(
      "POST",
      `/api/v1/support/grants/${grantId}/approve`,
      supportGrantSchema,
      { idempotencyKey },
    );
  }

  rejectSupportGrant(
    grantId: string,
    reason: string,
    idempotencyKey: string,
  ): Promise<SupportGrant> {
    return this.request(
      "POST",
      `/api/v1/support/grants/${grantId}/reject`,
      supportGrantSchema,
      { body: { reason }, idempotencyKey },
    );
  }

  revokeSupportGrant(
    grantId: string,
    idempotencyKey: string,
  ): Promise<SupportGrant> {
    return this.request(
      "POST",
      `/api/v1/support/grants/${grantId}/revoke`,
      supportGrantSchema,
      { idempotencyKey },
    );
  }

  // ---- approvals / runs ---------------------------------------------------

  listApprovals(params: PageParams = {}): Promise<Page<Approval>> {
    return this.request(
      "GET",
      `/api/v1/approvals${pageQueryString(params)}`,
      pageSchema(approvalSchema),
    );
  }

  /** What was decided, the last one first. */
  listDecidedApprovals(params: PageParams = {}): Promise<Page<Approval>> {
    return this.request(
      "GET",
      `/api/v1/approvals/decided${pageQueryString(params)}`,
      pageSchema(approvalSchema),
    );
  }

  getApproval(approvalId: string): Promise<Approval> {
    return this.request(
      "GET",
      `/api/v1/approvals/${approvalId}`,
      approvalSchema,
    );
  }

  /** Whom the viewer may hand this approval to: who may decide it, by name. */
  listApprovalCandidates(approvalId: string): Promise<ApprovalCandidate[]> {
    return this.request(
      "GET",
      `/api/v1/approvals/${approvalId}/candidates`,
      z.array(approvalCandidateSchema),
    );
  }

  /**
   * Hand this approval to a colleague who may decide it too: names whose
   * turn it is; any holder may still decide it.
   */
  nominateApproval(approvalId: string, nomineeId: string): Promise<Approval> {
    return this.request(
      "POST",
      `/api/v1/approvals/${approvalId}/nominate`,
      approvalSchema,
      { body: { nominee_id: nomineeId } },
    );
  }

  /** Who was reminded of this approval and who it was taken up to, oldest first. */
  listApprovalNotices(approvalId: string): Promise<ApprovalNotice[]> {
    return this.request(
      "GET",
      `/api/v1/approvals/${approvalId}/notices`,
      z.array(approvalNoticeSchema),
    );
  }

  /**
   * Decide an approval. A context's approval may need more than yes/no: a
   * reason per item it names (`reasons`, a quote's blocking price findings by
   * finding key) and the version of its subject the decider was shown
   * (`subject_version`), which the context's guard checks before anything is
   * recorded. The key makes a retry decide once.
   */
  decideApproval(
    approvalId: string,
    decision: {
      approve: boolean;
      comment?: string;
      reasons?: Record<string, string>;
      subject_version?: number;
    },
    idempotencyKey?: string,
  ): Promise<Approval> {
    return this.request(
      "POST",
      `/api/v1/approvals/${approvalId}/decisions`,
      approvalSchema,
      { body: decision, idempotencyKey },
    );
  }

  getRun(runId: string): Promise<Run> {
    return this.request("GET", `/api/v1/runs/${runId}`, runSchema);
  }

  getRunTimeline(runId: string): Promise<TimelineEvent[]> {
    return this.request(
      "GET",
      `/api/v1/runs/${runId}/timeline`,
      z.array(timelineEventSchema),
    );
  }

  // ---- dev demo (local only; the API refuses these in production) ---------

  listDemoUsers(): Promise<DemoUser[]> {
    return this.request(
      "GET",
      "/api/v1/dev/demo-users",
      z.array(demoUserSchema),
    );
  }

  createDevSession(subject: string): Promise<DevSessionInfo> {
    return this.request("POST", "/api/v1/dev/session", devSessionSchema, {
      body: { subject },
    });
  }

  // ---- platform inventories ----------------------------------------------

  listKnowledgeDocuments(
    params: PageParams & { domain?: string } = {},
  ): Promise<Page<KnowledgeDocument>> {
    const { domain, ...page } = params;
    const query = pageQueryString(page);
    const suffix = domain
      ? `${query ? `${query}&` : "?"}domain=${encodeURIComponent(domain)}`
      : query;
    return this.request(
      "GET",
      `/api/v1/knowledge/documents${suffix}`,
      pageSchema(knowledgeDocumentSchema),
    );
  }

  /** Upload a raw file for async ingestion (multipart). Returns the queued job. */
  async uploadKnowledgeDocument(
    file: File | Blob,
    meta: {
      title: string;
      filename?: string;
      domain?: string;
      classification?: string;
      source_version?: string;
      scope?: "tenant" | "global";
    },
  ): Promise<IngestJob> {
    const fetchImpl = this.options.fetchImpl ?? fetch;
    const form = new FormData();
    const filename =
      meta.filename ?? (file instanceof File ? file.name : "document");
    form.append("file", file, filename);
    form.append("title", meta.title);
    if (meta.domain) form.append("domain", meta.domain);
    if (meta.classification) form.append("classification", meta.classification);
    if (meta.source_version) form.append("source_version", meta.source_version);
    if (meta.scope) form.append("scope", meta.scope);

    // No Content-Type header: the browser sets multipart boundary itself.
    const headers: Record<string, string> = { Accept: "application/json" };
    const token = await this.options.getAccessToken?.();
    if (token) headers.Authorization = `Bearer ${token}`;

    const response = await fetchImpl(
      `${this.options.baseUrl}/api/v1/knowledge/documents`,
      { method: "POST", headers, body: form },
    );
    const json: unknown = await response.json().catch(() => null);
    if (!response.ok) {
      const parsed = errorResponseSchema.safeParse(json);
      throw new ApiError(
        response.status,
        parsed.success ? parsed.data : fallbackErrorBody(response.status, json),
      );
    }
    return ingestJobSchema.parse(json);
  }

  getIngestJob(jobId: string): Promise<IngestJob> {
    return this.request(
      "GET",
      `/api/v1/knowledge/documents/jobs/${jobId}`,
      ingestJobSchema,
    );
  }

  deleteKnowledgeDocument(documentId: string): Promise<void> {
    return this.requestNoContent(
      "DELETE",
      `/api/v1/knowledge/documents/${documentId}`,
    );
  }

  listMemoryItems(params: PageParams = {}): Promise<Page<MemoryItem>> {
    return this.request(
      "GET",
      `/api/v1/memory/items${pageQueryString(params)}`,
      pageSchema(memoryItemSchema),
    );
  }

  listIntegrations(): Promise<Integration[]> {
    return this.request(
      "GET",
      "/api/v1/integrations",
      z.array(integrationSchema),
    );
  }

  // ---- audit --------------------------------------------------------------

  /** The workspace's trail; `supportGrantId` narrows it to one support
   * grant's events, which is how a customer reads what a grant did. */
  listAuditEvents(
    params: PageParams & { supportGrantId?: string } = {},
  ): Promise<Page<AuditEvent>> {
    const { supportGrantId, ...page } = params;
    const query = pageQueryString(page);
    const suffix = supportGrantId
      ? `${query ? `${query}&` : "?"}support_grant_id=${encodeURIComponent(supportGrantId)}`
      : query;
    return this.request(
      "GET",
      `/api/v1/audit/events${suffix}`,
      pageSchema(auditEventSchema),
    );
  }
}

export type {
  Approval,
  ApprovalCandidate,
  ApprovalNotice,
  AuditEvent,
  MyWork,
  Page,
  PageParams,
  Run,
  TimelineEvent,
  WorkspaceMember,
};
