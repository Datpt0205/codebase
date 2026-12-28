/** The API refused to say who signed in, with its HTTP status. */
export class BootstrapRefused extends Error {
  constructor(readonly status: number) {
    super(`bootstrap failed (HTTP ${status})`);
  }
}

/** Why the pages did not open, in the words of the person in front of them:
 * what happened and what to do, never a library's own message. */
export function signInFailure(error: unknown): string {
  if (!(error instanceof BootstrapRefused))
    return "Kiểm tra mạng rồi thử lại. Nếu vẫn không được, báo quản trị viên.";
  if (error.status === 429)
    return "Bạn mở nhiều trang quá nhanh nên máy chủ tạm chặn. Đợi một phút rồi thử lại.";
  return `Máy chủ đang gặp lỗi (mã ${error.status}). Đợi vài phút rồi thử lại. Nếu vẫn không được, báo mã này cho quản trị viên.`;
}
