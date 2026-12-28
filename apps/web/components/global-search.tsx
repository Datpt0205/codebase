"use client";

import { useMemo, useState } from "react";
import { useRouter } from "next/navigation";
import { AutoComplete, Input } from "antd";
import { SearchOutlined } from "@ant-design/icons";
import { matches } from "../lib/search";
import type { NavItem } from "../lib/nav/types";

/**
 * The bar's search: the pages this person can open, by
 * name or by what they are for ("ha noi" finds "Hà Nội", `lib/search.ts`). It offers only
 * pages the sidebar offers; every page checks its scope again. A context with
 * a list of cases adds its own group of options here.
 */
export function GlobalSearch({ pages }: { pages: readonly NavItem[] }) {
  const router = useRouter();
  const [text, setText] = useState("");
  const query = text.trim();

  const options = useMemo(() => {
    if (!query) return [];
    const found = pages
      .filter((page) => matches(query, [page.label, page.hint]))
      .slice(0, 8)
      .map((page) => ({ value: page.href, label: page.label }));
    return found.length ? [{ label: "Trang", options: found }] : [];
  }, [pages, query]);

  return (
    <AutoComplete
      value={text}
      options={options}
      onChange={setText}
      onSelect={(href: string) => {
        setText("");
        router.push(href);
      }}
      defaultActiveFirstOption
      className="w-full max-w-md"
      notFoundContent={query ? "Không có trang nào khớp" : null}
    >
      <Input
        variant="filled"
        allowClear
        prefix={<SearchOutlined aria-hidden className="me-1" />}
        aria-label="Tìm kiếm"
        placeholder="Tìm trang"
      />
    </AutoComplete>
  );
}
