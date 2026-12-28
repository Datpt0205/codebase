/**
 * The setup code and the company's name typed on the public /setup page,
 * carried across the sign-in that follows, so the "Thiết lập lần đầu" screen
 * can claim them without asking again. In this tab's sessionStorage only, and
 * read once: whoever reads them removes them, whatever happens next. Storage
 * can be refused (a private window, a blocked site), and then the person
 * types them a second time.
 */
const KEY = "dw.setup.code";
const COMPANY = "dw.setup.company";

export interface KeptSetup {
  code: string;
  companyName: string | null;
}

export function keepSetupCode(code: string, companyName: string): void {
  try {
    window.sessionStorage.setItem(KEY, code);
    window.sessionStorage.setItem(COMPANY, companyName);
  } catch {
    // Not kept: the screen after sign-in asks for them.
  }
}

/**
 * The code a setup link carries in its fragment (`#ma=…`, printed by
 * `scripts/setup_code.py`), or null. A fragment is never sent to a server,
 * so the code reaches no access log; the page removes it from the address
 * bar once read (`dropSetupLink`).
 */
export function setupCodeFromLink(hash: string): string | null {
  const code = new URLSearchParams(hash.replace(/^#/, "")).get("ma")?.trim();
  return code && /^[A-Za-z0-9-]{1,64}$/.test(code) ? code : null;
}

/** The address without its fragment, so the code is not left in the bar or history. */
export function dropSetupLink(): void {
  const { pathname, search } = window.location;
  window.history.replaceState(window.history.state, "", pathname + search);
}

export function takeSetupCode(): KeptSetup | null {
  try {
    const code = window.sessionStorage.getItem(KEY);
    const companyName = window.sessionStorage.getItem(COMPANY);
    window.sessionStorage.removeItem(KEY);
    window.sessionStorage.removeItem(COMPANY);
    return code ? { code, companyName } : null;
  } catch {
    return null;
  }
}
