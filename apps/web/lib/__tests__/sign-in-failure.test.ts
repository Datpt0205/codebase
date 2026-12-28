import { describe, expect, it } from "vitest";
import { BootstrapRefused, signInFailure } from "../auth/sign-in-failure";

describe("why the pages did not open", () => {
  it("says to wait when too many pages were opened at once", () => {
    expect(signInFailure(new BootstrapRefused(429))).toContain(
      "Đợi một phút rồi thử lại",
    );
  });

  it("gives the code of any other refusal, to tell the admin", () => {
    expect(signInFailure(new BootstrapRefused(500))).toContain("mã 500");
  });

  it("never shows a library's own words", () => {
    const said = signInFailure(new TypeError("Failed to fetch"));
    expect(said).toContain("Kiểm tra mạng");
    expect(said).not.toContain("fetch");
  });
});
