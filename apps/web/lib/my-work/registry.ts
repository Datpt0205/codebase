import { approvalTitle } from "../../components/tool-approval";
import type { WorkSource } from "./types";

/** The platform's own source: the approvals the caller may decide. */
const approvalsWork: WorkSource = {
  key: "approvals",
  label: "Duyệt",
  page: "/approvals",
  title: (item) => approvalTitle(item.kind),
};

/**
 * Which source a row of "Việc của tôi" comes from: the
 * ONLY place that mapping is made.
 *
 * PLUG-IN POINT: a context whose API registers a source ships
 * `app/<context>/_meta/work.ts` and adds one import plus one entry here.
 */
const SOURCES: readonly WorkSource[] = [approvalsWork];

/**
 * The source answering to `key`. One the web does not know yet (a context
 * whose page is older than its API) shows its key and its codes as they are,
 * never another source's words.
 */
export function workSource(key: string): WorkSource {
  return (
    SOURCES.find((source) => source.key === key) ?? {
      key,
      label: key,
      page: "/",
      title: (item) => item.action,
    }
  );
}
