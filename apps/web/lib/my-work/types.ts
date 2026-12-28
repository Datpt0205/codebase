import type { MyWork } from "@dw/api-client";

export type MyWorkItem = MyWork["items"][number];

/**
 * A source of "Việc của tôi", as the home page words it:
 * the tag a row carries, the page that lists all of its work, and an item's
 * title from its codes, read from the source's own label table.
 */
export interface WorkSource {
  /** The `source` key the API answers with. */
  key: string;
  /** The tag on its rows (the worker's name, or "Duyệt"). */
  label: string;
  /** Its own list, every item of it. */
  page: string;
  title: (item: MyWorkItem) => string;
}
