/**
 * The platform's own kinds of notice (`dw_platform.application.
 * notification_kinds`), worded for the profile's "Thông báo".
 */
const platformNotificationKinds: Readonly<Record<string, string>> = {
  "platform.approval.remind": "Nhắc việc cần duyệt",
  "platform.approval.escalate": "Việc duyệt bị chậm (báo quản lý)",
  "platform.approval.nominated": "Được chuyển một việc cần duyệt",
  "platform.outbox.exhausted": "Việc nền bị dừng",
  "platform.mail_folder.quiet": "Hộp thư không có thư mới",
  "platform.mail_folder.back": "Hộp thư đã có thư lại",
};

/**
 * Every kind's words, the ONLY place the per-context tables are joined.
 *
 * PLUG-IN POINT: a context that sends notices ships
 * `app/<context>/_meta/notification-kinds.ts` and adds it here.
 */
const LABELS: Readonly<Record<string, string>> = {
  ...platformNotificationKinds,
};

/** A kind's words; one the web does not know yet shows its code. */
export function notificationKindLabel(code: string): string {
  return LABELS[code] ?? code;
}

/** Why a kind cannot be turned off (the server's `required`). */
export const REQUIRED_REASON: Readonly<
  Record<"approval" | "erp_write", string>
> = {
  approval: "Việc bạn phải duyệt luôn được báo.",
  erp_write:
    "Kết quả ghi vào hệ thống của công ty luôn được báo: ghi chưa rõ phải kiểm tra ở đó.",
};
