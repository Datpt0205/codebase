import { ApiError } from "@dw/api-client";

/**
 * Vietnamese for a refusal the API names by a code in its details, where the
 * server's own sentence is still English, by the context that owns the codes.
 * A code belongs to one table only, and never to a refusal the platform
 * raises: the platform words its own sentences, and a code in two tables would
 * read whichever was merged last. `error-message.test.ts` holds both.
 */
export const REFUSAL_TABLES: Readonly<
  Record<string, Readonly<Record<string, string>>>
> = {
  // PLUG-IN POINT: a bounded context adds its table here:
  //   <context>: <CONTEXT>_REFUSALS,
};

const REFUSALS: Readonly<Record<string, string>> = Object.assign(
  {},
  ...Object.values(REFUSAL_TABLES),
);

/** The Vietnamese for a refusal's `details.rule`, else `details.reason`. */
function refusalSentence(details: Record<string, unknown> | undefined) {
  for (const key of ["rule", "reason"] as const) {
    const code = details?.[key];
    if (typeof code === "string" && Object.hasOwn(REFUSALS, code))
      return REFUSALS[code];
  }
  return null;
}

/**
 * What to say for a failure the server did not word: a proxy's page (Caddy
 * or the CDN answering 502/504 while the API restarts), FastAPI's own 422, a
 * body that is not JSON. The client reads each as `HTTP <status>`, with a code
 * from the status (`fallbackErrorBody`); "HTTP 502" on a toast told a person
 * neither what happened nor what to do (UAT 2026-12-09). The API's own 500
 * words itself (`internal_error_response`).
 */
const UNWORDED: Readonly<Record<string, string>> = {
  validation_failed:
    "Dữ liệu nhập chưa hợp lệ. Kiểm tra lại các ô rồi gửi lại.",
  unauthenticated: "Phiên đăng nhập đã hết hạn. Đăng nhập lại rồi thử lại.",
  permission_denied:
    "Bạn không có quyền làm việc này. Nhờ quản trị viên cấp quyền nếu cần.",
  not_found:
    "Không tìm thấy mục này: có thể nó đã bị xóa hoặc chuyển đi. Tải lại trang.",
  conflict:
    "Hồ sơ vừa thay đổi hoặc đã sang bước khác nên chưa làm được việc này. Tải lại trang để xem bản mới nhất rồi thử lại.",
  payload_too_large: "Tệp hoặc dữ liệu gửi lên quá lớn.",
  unsupported_media_type: "Định dạng tệp này không được hỗ trợ.",
  rate_limited: "Bạn thao tác quá nhanh. Đợi một lát rồi thử lại.",
  upstream_unavailable:
    "Máy chủ đang không phản hồi (có thể đang khởi động lại). Thử lại sau ít phút.",
  timeout: "Máy chủ phản hồi quá lâu. Thử lại sau ít phút.",
};

/** What a refusal because the data moved on tells a person to do. */
export const MOVED_ON = UNWORDED.conflict!;

const UNEXPECTED =
  "Hệ thống gặp lỗi ngoài dự kiến nên chưa làm được việc này. Thử lại sau; nếu vẫn lỗi, gửi mã yêu cầu cho quản trị viên.";

/** A letter only Vietnamese writes among the languages a server answers in. */
const VIETNAMESE =
  /[ăâđêôơưàáảãạằắẳẵặầấẩẫậèéẻẽẹềếểễệìíỉĩịòóỏõọồốổỗộờớởỡợùúủũụừứửữựỳýỷỹỵ]/i;

/**
 * True when the body is the client's stand-in for a failure with no sentence,
 * or the server's sentence is not Vietnamese: a refusal a context still
 * words in English reads its code's Vietnamese instead, never the English
 * (E2E TC01-09, 2026-12-21: a 409 a case owner caused said nothing they could read).
 */
function unworded(error: ApiError): boolean {
  const said = error.body.message;
  return /^HTTP \d{3}$/.test(said) || !VIETNAMESE.test(said.normalize("NFC"));
}

/** The sentence, without the request id `RegionState` shows on its own. */
function sentence(error: unknown): string {
  if (error instanceof ApiError) {
    const refused = refusalSentence(error.body.details);
    if (refused) return refused;
    if (!unworded(error)) return error.body.message;
    const said = UNWORDED[error.body.code] ?? UNEXPECTED;
    const fields = error.body.details?.fields;
    return typeof fields === "string" && fields !== ""
      ? `${said} Ô chưa hợp lệ: ${fields}.`
      : said;
  }
  if (error instanceof Error) return error.message;
  return String(error);
}

/**
 * The sentence to show a person when a call fails.
 *
 * `ApiError.message` is `"<code>: <sentence>"` because the code is what a
 * developer reading a stack trace needs. A seller reading a toast does not:
 * "validation_failed: hai đầu quan hệ chưa có trên bản đồ" leaks a machine
 * word into the product. A refusal whose code has Vietnamese here reads that;
 * any other reads the server's sentence, and the code stays in the console.
 */
export function errorMessage(error: unknown): string {
  const said = sentence(error);
  // A server failure is the one someone looks up in the log, by this id, and
  // a toast has no room for `RegionState`'s request-id line.
  const requestId = error instanceof ApiError ? error.body.request_id : null;
  return requestId && error instanceof ApiError && error.status >= 500
    ? `${said} (Mã yêu cầu: ${requestId})`
    : said;
}

/** The server's machine code, when there is one — for branching, not display. */
export function errorCode(error: unknown): string | null {
  return error instanceof ApiError ? error.body.code : null;
}

/**
 * A failure, as the shared `RegionState` reads it (`stateForError` in
 * `@dw/ui` owns which code draws which state): the server's code and sentence
 * (never `"<code>: …"`), or `"offline"` when the request never reached the
 * server (ui-quality.md section 4) — the browser says it is offline, or `fetch`
 * rejected with its network TypeError ("Failed to fetch", Firefox's
 * "NetworkError…", Safari's "Load failed").
 */
export function toRegionError(
  error: unknown,
): { code: string; message: string; requestId?: string | null } | "offline" {
  if (error instanceof ApiError) {
    return {
      code: error.body.code,
      message: sentence(error),
      requestId: error.body.request_id ?? null,
    };
  }
  if (
    (typeof navigator !== "undefined" && navigator.onLine === false) ||
    (error instanceof TypeError &&
      /fetch|network|load failed/i.test(error.message))
  ) {
    return "offline";
  }
  return { code: "internal", message: sentence(error) };
}
