import { z } from "zod";

/** Mirrors dw_platform approval + dw_agent_runtime run/timeline views. */

export const approvalSchema = z.object({
  id: z.string().uuid(),
  approval_type: z.string(),
  reason: z.string(),
  status: z.enum(["pending", "approved", "rejected", "cancelled"]),
  run_id: z.string().uuid().nullable(),
  payload: z.record(z.string(), z.unknown()),
  created_at: z.string().nullable(),
  decided_at: z.string().nullable(),
  /** The server refuses a blank comment for these; the form must require one. */
  requires_comment: z.boolean(),
  /**
   * The scope a decider must hold besides `approvals.decide`, stamped when the
   * request was raised (ADR 0004). The server enforces it; a page reads it to
   * say why a decision is locked, never to infer one from `approval_type`.
   */
  required_scope: z.string().nullable(),
  /**
   * The server's answer to "may the viewer decide this": `approvals.decide`
   * and the stamped scope, by the checks the decision itself runs. A page locks
   * on this, never on the session's `hasScope`, which lets `platform_admin`
   * pass a scope a stamped approval does not let it pass.
   */
  can_decide: z.boolean(),
  /** The viewer raised this request, so may withdraw it without any scope, unless `refused_as_maker`. */
  requested_by_me: z.boolean(),
  /**
   * The viewer made what is decided (its requester, or a maker the raiser
   * named) on a type that needs a second person: the server refuses them
   * both decisions, withdrawing included.
   */
  refused_as_maker: z.boolean(),
  /**
   * Whose turn it is, by name: who it was handed to, or
   * null. Any holder may still decide it.
   */
  nominee_name: z.string().nullable(),
  /** It was handed to the viewer. */
  nominated_to_me: z.boolean(),
  /**
   * Why the viewer may not hand it to a colleague, or null when they may:
   * the server's answer, which its `nominate` route enforces.
   */
  hand_over_refusal: z
    .enum(["decided", "maker", "not_a_decider", "type_not_handed_over"])
    .nullable(),
});
export type Approval = z.infer<typeof approvalSchema>;

/** A colleague the approval may be handed to. */
export const approvalCandidateSchema = z.object({
  user_id: z.string().uuid(),
  name: z.string(),
});
export type ApprovalCandidate = z.infer<typeof approvalCandidateSchema>;

/**
 * One person the reminders lane told of an approval
 * (`GET /approvals/{id}/notices`): reminded as one who may
 * decide it, or told as one above them. By name; no member's id.
 */
export const approvalNoticeSchema = z.object({
  stage: z.enum(["remind", "escalate"]),
  recipient_name: z.string(),
  told_at: z.string(),
});
export type ApprovalNotice = z.infer<typeof approvalNoticeSchema>;

export const runSchema = z.object({
  id: z.string().uuid(),
  status: z.enum([
    "pending",
    "running",
    "waiting_approval",
    "completed",
    "failed",
    "cancelled",
  ]),
  worker_id: z.string(),
  worker_version: z.string(),
  graph_version: z.string(),
  result: z.record(z.string(), z.unknown()).nullable(),
  error: z.record(z.string(), z.unknown()).nullable(),
  approval_request_id: z.string().uuid().nullable(),
  release_manifest_ref: z.string().nullable(),
});
export type Run = z.infer<typeof runSchema>;

export const timelineEventSchema = z.object({
  action: z.string(),
  resource_type: z.string(),
  resource_id: z.string(),
  policy_decision: z.string().nullable(),
  occurred_at: z.string(),
  details: z.record(z.string(), z.unknown()),
});
export type TimelineEvent = z.infer<typeof timelineEventSchema>;
