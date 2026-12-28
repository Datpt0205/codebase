import { z } from "zod";

export const knowledgeDocumentSchema = z.object({
  document_id: z.string().uuid(),
  title: z.string(),
  domain: z.string(),
  classification: z.string(),
  source_version: z.string(),
  index_version: z.string().nullable(),
  chunk_count: z.number().int(),
  created_at: z.string(),
  scope: z.string(),
});
export type KnowledgeDocument = z.infer<typeof knowledgeDocumentSchema>;

export const ingestJobSchema = z.object({
  job_id: z.string().uuid(),
  status: z.string(),
  title: z.string(),
  filename: z.string(),
  scope: z.string(),
  attempts: z.number().int(),
  error: z.string().nullable(),
  // Non-empty when the file was indexed but not read whole. `error` means the
  // job failed; a partial read is the third state, and the uploader is the only
  // person who can do anything about it.
  warnings: z.array(z.string()),
  document_id: z.string().uuid().nullable(),
  chunk_count: z.number().int().nullable(),
  created_at: z.string(),
  updated_at: z.string(),
});
export type IngestJob = z.infer<typeof ingestJobSchema>;

export const memoryItemSchema = z.object({
  memory_id: z.string().uuid(),
  worker_id: z.string(),
  memory_type: z.string(),
  content: z.string(),
  confidence: z.number(),
  classification: z.string(),
  provenance_count: z.number().int(),
  valid_from: z.string(),
  // When a newer fact took its place; null while it is still in use.
  valid_until: z.string().nullable().default(null),
  created_by_run_id: z.string().uuid(),
});
export type MemoryItem = z.infer<typeof memoryItemSchema>;

export const integrationSchema = z.object({
  tool: z.string(),
  version: z.string(),
  description: z.string(),
  side_effect_level: z.string(),
  approval_policy: z.string(),
  requires_approval: z.boolean(),
  idempotent: z.boolean(),
  timeout_seconds: z.number().int(),
  required_scopes: z.array(z.string()),
});
export type Integration = z.infer<typeof integrationSchema>;

/**
 * The workspace roster. Every business record stores an owner as a bare user
 * id; this is what turns one into a person the UI can show or pick.
 */
export const workspaceMemberSchema = z.object({
  user_id: z.string().uuid(),
  display_name: z.string(),
  email: z.string().nullable(),
  role_keys: z.array(z.string()),
  department: z.string(),
  // Extra permission sets granted to this member on top of their role scopes.
  permission_set_keys: z.array(z.string()),
  // An account an automated lane acts as (a `service|` subject): nobody signs
  // in as it, and only a platform admin removes it. Absent from an older API:
  // read as a person, which the server still refuses to remove if it is not.
  service: z.boolean().optional(),
});
export type WorkspaceMember = z.infer<typeof workspaceMemberSchema>;

/**
 * Admin console read models. Unlike the operator-only /platform provisioning
 * views, these are tenant-scoped: an org admin manages the workspaces, tenant
 * settings and role catalog of their own tenant.
 */

// A department/workspace of the caller's tenant. `archived` hides it from
// day-to-day use without deleting the records that reference it.
export const adminWorkspaceSchema = z.object({
  workspace_id: z.string().uuid(),
  slug: z.string(),
  name: z.string(),
  member_count: z.number().int(),
  archived: z.boolean(),
});
export type AdminWorkspace = z.infer<typeof adminWorkspaceSchema>;

// The caller's tenant, as the settings form reads and writes it. `slug` and
// `status` are read-only here; only name/timezone/locale are editable.
// The autonomy levels a Digital Worker runs at, lowest to highest. Mirrors
// `dw_kernel.autonomy.AUTONOMY_LEVELS` across the API boundary; the order is the
// meaning, and a later level may do everything an earlier one may.
export const autonomyLevelSchema = z.enum(["A0", "A1", "A2", "A3", "A4"]);
export type AutonomyLevel = z.infer<typeof autonomyLevelSchema>;

export const adminTenantSchema = z.object({
  tenant_id: z.string(),
  slug: z.string(),
  name: z.string(),
  timezone: z.string().nullable(),
  locale: z.string().nullable(),
  status: z.string(),
  // How much of the tenant's CRM data a member can see: "open" (everyone in the
  // workspace sees everything) or "restricted" (a manager sees only their own
  // team's records, following the reporting hierarchy).
  record_visibility: z.string(),
  // The most autonomy any of this tenant's workers may run at. It lowers a
  // worker's own level and never raises it.
  max_autonomy_level: autonomyLevelSchema,
});
export type AdminTenant = z.infer<typeof adminTenantSchema>;

// One role in the tenant's catalog and the scopes it grants. Read-only: roles
// are versioned config changed by deploy, not from the UI.
export const adminRoleSchema = z.object({
  key: z.string(),
  name: z.string(),
  scopes: z.array(z.string()),
  // Only a Platform Admin grants it, or acts on the sign-in of its holder;
  // decided by the server's own rule, never by a list kept here.
  administrative: z.boolean(),
  // Offered by the role picker (`platform.roles.assignable`). A role
  // not offered is still listed, so a member already holding one reads by
  // its name.
  assignable: z.boolean(),
});
export type AdminRole = z.infer<typeof adminRoleSchema>;

// A named bundle of scopes an admin can grant to individual members on top of
// their role. Read-only catalog; granting happens per-member on the Members
// page. Same shape as a role, but granted individually rather than by role.
export const adminPermissionSetSchema = z.object({
  key: z.string(),
  name: z.string(),
  scopes: z.array(z.string()),
});
export type AdminPermissionSet = z.infer<typeof adminPermissionSetSchema>;

// A permission set given to a member for a time while someone is away. `state` is the server's reading at its own time:
// not begun, in force, over, or revoked. `on_behalf_of` names the person away
// and grants nothing.
export const memberGrantPersonSchema = z.object({
  user_id: z.string(),
  display_name: z.string(),
});
export type MemberGrantPerson = z.infer<typeof memberGrantPersonSchema>;

export const memberGrantStateSchema = z.enum([
  "upcoming",
  "active",
  "ended",
  "revoked",
]);
export type MemberGrantState = z.infer<typeof memberGrantStateSchema>;

export const memberGrantSchema = z.object({
  id: z.string(),
  grantee: memberGrantPersonSchema,
  permission_set_key: z.string(),
  permission_set_name: z.string(),
  valid_from: z.string(),
  valid_until: z.string(),
  on_behalf_of: memberGrantPersonSchema.nullable(),
  reason: z.string(),
  granted_by: memberGrantPersonSchema.nullable(),
  created_at: z.string(),
  revoked_at: z.string().nullable(),
  state: memberGrantStateSchema,
});
export type MemberGrant = z.infer<typeof memberGrantSchema>;

// A sign-in account this tenant created from the members screen
// (/admin/accounts), matched to a member by email.
export const loginAccountSchema = z.object({
  email: z.string(),
  enabled: z.boolean(),
});
export type LoginAccount = z.infer<typeof loginAccountSchema>;

// The temporary password is in the answer once; a replay of the same
// Idempotency-Key answers null, because the server never stores it.
export const createdLoginAccountSchema = z.object({
  user_id: z.string(),
  email: z.string().nullable(),
  display_name: z.string(),
  temporary_password: z.string().nullable(),
});
export type CreatedLoginAccount = z.infer<typeof createdLoginAccountSchema>;

export const temporaryPasswordSchema = z.object({
  user_id: z.string(),
  temporary_password: z.string().nullable(),
});
export type TemporaryPassword = z.infer<typeof temporaryPasswordSchema>;

// A separation-of-duty rule: no membership may hold a scope from each side.
// `waivable` false means no tenant can lift it. `waiver` is this tenant's open
// decision to lift it, with the reason recorded when it was made.
export const adminSodWaiverSchema = z.object({
  reason: z.string(),
  granted_by: z.string(),
  granted_at: z.string(),
  // Null while it waits for a second admin; until then it lifts nothing.
  confirmed_by: z.string().nullable(),
  confirmed_at: z.string().nullable(),
});
export type AdminSodWaiver = z.infer<typeof adminSodWaiverSchema>;

export const adminSodRuleSchema = z.object({
  key: z.string(),
  description: z.string(),
  left_scopes: z.array(z.string()),
  right_scopes: z.array(z.string()),
  waivable: z.boolean(),
  waiver: adminSodWaiverSchema.nullable(),
});
export type AdminSodRule = z.infer<typeof adminSodRuleSchema>;

// A background event that spent its attempts and waits for an admin to send
// it back. `error_kind` is the kind of its error only, never the
// text, which can carry what the failing statement held.
export const stalledEventSchema = z.object({
  id: z.string(),
  event_type: z.string(),
  occurred_at: z.string(),
  attempts: z.number().int(),
  error_kind: z.string(),
});
export type StalledEvent = z.infer<typeof stalledEventSchema>;

// Each mailbox's state: per member whose mail a DW reads,
// what the watch lane stored of the inbound and outbound folders (null: not
// looked at yet, or no outbox share on the worker) and each context's last
// sent and failed mail. No subject, sender or body of any mail.
export const mailboxSendSchema = z.object({
  context: z.string(),
  last_sent_at: z.string().nullable(),
  last_failed_at: z.string().nullable(),
  last_failed: z
    .enum([
      "not_connected",
      "write_failed",
      "flow_failed",
      "no_receipt",
      "withdrawn",
    ])
    .nullable(),
});
export type MailboxSend = z.infer<typeof mailboxSendSchema>;

export const mailboxSchema = z.object({
  user_id: z.string(),
  display_name: z.string(),
  mailbox: z.string(),
  read_by: z.array(z.string()),
  watched_since: z.string().nullable(),
  last_mail_at: z.string().nullable(),
  quiet_since: z.string().nullable(),
  outbox_connected: z.boolean().nullable(),
  sends: z.array(mailboxSendSchema),
});
export type Mailbox = z.infer<typeof mailboxSchema>;

// One message in the caller's own in-app inbox. `link` is an app-relative
// path (the database refuses anything else).
export const notificationSchema = z.object({
  id: z.string(),
  title: z.string(),
  body: z.string(),
  link: z.string().nullable(),
  created_at: z.string(),
  read_at: z.string().nullable(),
});
export type AppNotification = z.infer<typeof notificationSchema>;

export const inboxSchema = z.object({
  items: z.array(notificationSchema),
  unread: z.number().int(),
});
export type Inbox = z.infer<typeof inboxSchema>;

// One "Việc của tôi" across every DW. `source` is
// `approvals` or a context's key; `kind` and `action` are that source's codes,
// worded by its own label table on the page. Never an amount.
export const myWorkItemSchema = z.object({
  source: z.string(),
  kind: z.string(),
  id: z.string(),
  action: z.string(),
  subject: z.string().nullable(),
  due: z.string().nullable(),
  late: z.boolean(),
  since: z.string(),
  link: z.string(),
});
export type MyWorkItem = z.infer<typeof myWorkItemSchema>;

export const myWorkSchema = z.object({
  items: z.array(myWorkItemSchema),
  unanswered: z.array(z.string()),
  more: z.array(z.string()),
});
export type MyWork = z.infer<typeof myWorkSchema>;

// Whether this deployment pushes to phones, and the VAPID
// public key a browser subscribes with (`GET /push/key`).
export const pushKeySchema = z.object({
  enabled: z.boolean(),
  public_key: z.string().nullable(),
});
export type PushKey = z.infer<typeof pushKeySchema>;

// A person's daily quiet time for pushes: `starts` to
// `ends`, HH:MM, in `time_zone` (IANA); `starts` after `ends` spans midnight.
export const quietHoursSchema = z.object({
  starts: z.string(),
  ends: z.string(),
  time_zone: z.string(),
});
export type QuietHours = z.infer<typeof quietHoursSchema>;

// Which kinds of notice push for the caller here (`GET /push/preferences`):
// the kinds that reached them, each on or off, `required` naming why one
// cannot be turned off.
export const notificationKindChoiceSchema = z.object({
  code: z.string(),
  push: z.boolean(),
  required: z.enum(["approval", "erp_write"]).nullable(),
});
export type NotificationKindChoice = z.infer<
  typeof notificationKindChoiceSchema
>;
export const pushPreferencesSchema = z.object({
  kinds: z.array(notificationKindChoiceSchema),
  quiet: quietHoursSchema.nullable(),
});
export type PushPreferences = z.infer<typeof pushPreferencesSchema>;

// The caller's own mail signature (`GET /me/mail-signature`): null when none is set; `appended` is exactly what follows a mail's
// body when it is sent (the separator and the signature, or ""), so a send
// preview appends it and writes no separator of its own.
export const mailSignatureSchema = z.object({
  signature: z.string().nullable(),
  appended: z.string(),
  max_length: z.number().int(),
});
export type MailSignature = z.infer<typeof mailSignatureSchema>;

// The mail sandbox's page (`GET /test-mail`): on the team's
// dev and staging stacks only; `enabled` false everywhere else, the site
// included, and the page is then not in the menu.
export const sandboxRecipientSchema = z.object({
  email: z.string(),
  display_name: z.string(),
});
export type SandboxRecipient = z.infer<typeof sandboxRecipientSchema>;
export const mailSandboxSchema = z.object({
  enabled: z.boolean(),
  recipients: z.array(sandboxRecipientSchema),
  max_files: z.number().int(),
  max_bytes: z.number().int(),
});
export type MailSandbox = z.infer<typeof mailSandboxSchema>;
// A mail the sandbox holds to a customer (`GET /test-mail/replies`).
export const sandboxMailSchema = z.object({
  message_id: z.string(),
  subject: z.string(),
  sender: z.string(),
  sent_at: z.string(),
  // Whom it went to (To and Cc), so a reply knows who answers whom.
  to: z.array(z.string()).default([]),
});
export type SandboxMail = z.infer<typeof sandboxMailSchema>;

// A workspace member as the reporting-hierarchy editor reads it: who they are,
// the roles they hold, and who they report to. `manager_user_id` is null for a
// root of the tree; the API rejects an edit that would create a cycle.
export const hierarchyMemberSchema = z.object({
  user_id: z.string().uuid(),
  display_name: z.string(),
  email: z.string().nullable(),
  role_keys: z.array(z.string()),
  manager_user_id: z.string().nullable(),
});
export type HierarchyMember = z.infer<typeof hierarchyMemberSchema>;
