/**
 * A first guess at the company's name from a work email's domain, for the
 * first-setup forms to prefill (`trang@acme.com` is "Acme"). Only a
 * suggestion the person edits: the label before the top-level domain, past a
 * generic second level (`nam-viet.com.vn` is "Nam-viet"); empty when
 * the address has no such domain.
 */
const SECOND_LEVEL = new Set(["com", "co", "net", "org", "gov", "edu", "ac"]);

export function companyNameFromEmail(email: string): string {
  const domain = email.trim().toLowerCase().split("@")[1] ?? "";
  const labels = domain.split(".").filter(Boolean);
  if (labels.length < 2) return "";
  labels.pop();
  while (labels.length > 1 && SECOND_LEVEL.has(labels[labels.length - 1]!)) {
    labels.pop();
  }
  const name = labels[labels.length - 1]!;
  return name.charAt(0).toUpperCase() + name.slice(1);
}
