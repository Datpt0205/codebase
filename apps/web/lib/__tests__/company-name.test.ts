import { describe, expect, it } from "vitest";
import { companyNameFromEmail } from "../company-name";

describe("a company's name guessed from a work email", () => {
  it.each([
    ["trang@acme.com", "Acme"],
    [" Trang@ACME.COM ", "Acme"],
    ["it@mail.acme.co.jp", "Acme"],
    ["pic@nam-viet.com.vn", "Nam-viet"],
    ["it@factory.local", "Factory"],
  ])("%s is %s", (email, name) => {
    expect(companyNameFromEmail(email)).toBe(name);
  });

  it.each(["", "trang", "trang@", "trang@localhost"])(
    "%j has no guess",
    (email) => {
      expect(companyNameFromEmail(email)).toBe("");
    },
  );
});
