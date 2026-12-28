import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import { ApiError, fallbackErrorBody } from "@dw/api-client";
import { REFUSAL_TABLES, errorMessage, toRegionError } from "../error-message";

function refusal(
  message: string,
  details: Record<string, unknown>,
  code = "conflict",
): ApiError {
  return new ApiError(409, { code, message, details });
}

describe("errorMessage: a refusal in Vietnamese", () => {
  it("reads the server's own sentence for a separation-of-duties refusal", () => {
    // `maker_checker` is raised by the platform's strict approvals as well as
    // by a context: each words its own refusal, and no context table speaks for it.
    const said =
      "tách nhiệm: người đề xuất phiên bản quy tắc không tự quyết được";
    expect(errorMessage(refusal(said, { rule: "maker_checker" }))).toBe(said);
  });

  it("keeps the server's sentence where the server words it in Vietnamese", () => {
    const said = "phiên bản quy tắc không còn chờ quyết định này";
    expect(errorMessage(refusal(said, { rule: "decision_stale" }))).toBe(said);
    const gone = "mẫu của các tệp đã tạo ở phiên bản hồ sơ này không còn";
    expect(
      errorMessage(refusal(gone, { reason: "template_version_gone" })),
    ).toBe(gone);
  });

  it("falls back to the server's sentence for a code it has no words for", () => {
    expect(
      errorMessage(refusal("Không đủ quyền", { rule: "toString" }, "x")),
    ).toBe("Không đủ quyền");
    expect(errorMessage(refusal("Không đủ quyền", {}))).toBe("Không đủ quyền");
  });
});

describe("errorMessage: a failure the server did not word", () => {
  // A toast read "internal error" for a 500, and a proxy's
  // 502 read "HTTP 502": neither said what happened or what to do.
  it("adds the request id to a server failure's own sentence", () => {
    const said = "Hệ thống gặp lỗi ngoài dự kiến nên chưa làm được việc này.";
    const error = new ApiError(500, {
      code: "internal",
      message: said,
      details: {},
      request_id: "req-42",
    });
    expect(errorMessage(error)).toBe(`${said} (Mã yêu cầu: req-42)`);
    // The shared error state shows the id on its own line, not twice.
    const state = toRegionError(error) as {
      message: string;
      requestId?: string | null;
    };
    expect(state.message).toBe(said);
    expect(state.requestId).toBe("req-42");
  });

  it("words a 500 that came with no body at all", () => {
    const error = new ApiError(500, fallbackErrorBody(500, "<html>"));
    expect(errorMessage(error)).toMatch(/^Hệ thống gặp lỗi ngoài dự kiến/);
  });

  it("reads a proxy's 502 while the API restarts as the server not answering", () => {
    const error = new ApiError(502, fallbackErrorBody(502, null));
    expect(error.body.code).toBe("upstream_unavailable");
    expect(errorMessage(error)).toMatch(/^Máy chủ đang không phản hồi/);
  });

  it.each([
    [401, "unauthenticated", /^Phiên đăng nhập đã hết hạn/],
    [403, "permission_denied", /^Bạn không có quyền/],
    [413, "payload_too_large", /quá lớn/],
    [429, "rate_limited", /quá nhanh/],
    [504, "timeout", /quá lâu/],
    [418, "internal", /^Hệ thống gặp lỗi ngoài dự kiến/],
  ])("HTTP %i with no body reads %s in Vietnamese", (status, code, said) => {
    const error = new ApiError(status, fallbackErrorBody(status, null));
    expect(error.body.code).toBe(code);
    expect(errorMessage(error)).toMatch(said);
    expect(errorMessage(error)).not.toMatch(/HTTP \d/);
  });

  it("names the fields FastAPI's own 422 refused", () => {
    const body = fallbackErrorBody(422, {
      detail: [
        {
          loc: ["body", "email"],
          msg: "value is not a valid email",
          type: "value_error",
        },
        { loc: ["body", "email"], msg: "again", type: "value_error" },
        { loc: ["query", "limit"], msg: "too big", type: "less_than_equal" },
      ],
    });
    expect(body.code).toBe("validation_failed");
    expect(errorMessage(new ApiError(422, body))).toBe(
      "Dữ liệu nhập chưa hợp lệ. Kiểm tra lại các ô rồi gửi lại. Ô chưa hợp lệ: email, query.limit.",
    );
  });

  it("never shows a refusal's English: its code's Vietnamese instead", () => {
    const english = new ApiError(409, {
      code: "conflict",
      message: "the case does not wait on this step",
      details: { case_id: "c1" },
      request_id: "req-1",
    });
    expect(errorMessage(english)).toMatch(/^Hồ sơ vừa thay đổi/);
    const denied = new ApiError(403, {
      code: "permission_denied",
      message: "not allowed",
      details: {},
      request_id: "req-1",
    });
    expect(errorMessage(denied)).toMatch(/^Bạn không có quyền/);
  });

  it("keeps a sentence the server worded, whatever its status", () => {
    const said = "Không giao được quyền quản trị viên công ty cho An: ...";
    const error = new ApiError(409, {
      code: "conflict",
      message: said,
      details: { rule: "sod_price_vs_member_admin" },
      request_id: "req-1",
    });
    expect(errorMessage(error)).toBe(said);
  });
});

/** Every Python source file under `dir`. */
function pythonFiles(dir: string): string[] {
  return readdirSync(dir).flatMap((name) => {
    const path = join(dir, name);
    if (statSync(path).isDirectory()) return pythonFiles(path);
    return name.endsWith(".py") ? [path] : [];
  });
}

/** The Python source under each `dir`, joined. */
function pythonSource(...dirs: string[]): string {
  return dirs
    .flatMap(pythonFiles)
    .map((file) => readFileSync(file, "utf-8"))
    .join("\n");
}

const REPO = join(__dirname, "../../../..");

describe("the refusal tables", () => {
  it("give each code one owner among the contexts", () => {
    // Merged into one lookup, a code in two tables reads whichever came last,
    // with nothing to say so (failure-modes #2).
    const owners = new Map<string, string[]>();
    for (const [context, table] of Object.entries(REFUSAL_TABLES))
      for (const code of Object.keys(table))
        owners.set(code, [...(owners.get(code) ?? []), context]);
    const shared = [...owners].filter(([, by]) => by.length > 1);
    expect(shared).toEqual([]);
  });

  it("never speak for a code the platform raises", () => {
    // The platform words its own refusals (approval_flow's `maker_checker`
    // is read on /approvals, for every context's strict approvals): a
    // context's sentence for one of its codes would read on every one of them.
    // Every bounded context, not only those with a table here: a context
    // without one is not the platform. The import-linter
    // independence contract in the root pyproject is where they are listed.
    const independent = /type = "independence"\s*modules = \[([^\]]*)\]/.exec(
      readFileSync(join(REPO, "pyproject.toml"), "utf-8"),
    );
    const contexts = new Set([
      ...Object.keys(REFUSAL_TABLES).map((context) => `dw_${context}`),
      ...(independent?.[1]?.match(/dw_\w+/g) ?? []),
    ]);
    const platform = pythonSource(
      ...readdirSync(join(REPO, "packages/python"))
        .filter((name) => !contexts.has(name))
        .map((name) => join(REPO, "packages/python", name, "src")),
      ...["api", "worker"].map((app) => join(REPO, "apps", app, "src")),
    );
    const raised = Object.entries(REFUSAL_TABLES).flatMap(([context, table]) =>
      Object.keys(table)
        .filter((code) => platform.includes(`"${code}"`))
        .map((code) => `${context}:${code}`),
    );
    expect(raised).toEqual([]);
  });
});
