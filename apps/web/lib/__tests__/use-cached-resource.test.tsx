import { act, renderHook, waitFor } from "@testing-library/react";
import { App } from "antd";
import { afterEach, describe, expect, it, vi } from "vitest";

// The hook folds the active workspace into its cache key. Mock the auth hook so
// the test can move the caller between workspaces and watch the effect refetch.
let activeWorkspaceId: string | null = "ws-A";
vi.mock("../auth/auth-context", () => ({
  useAuth: () => ({
    active: activeWorkspaceId ? { workspaceId: activeWorkspaceId } : null,
  }),
}));

import { useCachedResource } from "../use-cached-resource";

afterEach(() => {
  activeWorkspaceId = "ws-A";
  vi.restoreAllMocks();
});

describe("useCachedResource — workspace isolation", () => {
  it("refetches when the active workspace changes", async () => {
    const load = vi.fn(async () => activeWorkspaceId);
    const { result, rerender } = renderHook(
      () => useCachedResource("leads:page1", load),
      { wrapper: App },
    );

    await waitFor(() => expect(result.current.data).toBe("ws-A"));
    expect(load).toHaveBeenCalledTimes(1);

    // The user switches workspace: same raw key, new context.
    activeWorkspaceId = "ws-B";
    rerender();

    await waitFor(() => expect(result.current.data).toBe("ws-B"));
    expect(load).toHaveBeenCalledTimes(2);
  });

  it("does not serve one workspace's cache under another", async () => {
    const load = vi.fn(async () => `data-for-${activeWorkspaceId}`);
    const first = renderHook(() => useCachedResource("accounts", load), {
      wrapper: App,
    });
    await waitFor(() =>
      expect(first.result.current.data).toBe("data-for-ws-A"),
    );
    first.unmount();

    activeWorkspaceId = "ws-B";
    const second = renderHook(() => useCachedResource("accounts", load), {
      wrapper: App,
    });
    // Must not flash ws-A's cached value; the ws-B entry is separate.
    await waitFor(() =>
      expect(second.result.current.data).toBe("data-for-ws-B"),
    );
  });
});

describe("useCachedResource — refresh keeps what is on screen", () => {
  it("never empties the data while a refresh is in flight", async () => {
    let answer = "first";
    let release: () => void = () => {};
    const load = vi.fn(
      () =>
        new Promise<string>((resolve) => {
          const value = answer;
          release = () => resolve(value);
          if (value === "first") resolve(value);
        }),
    );
    const { result } = renderHook(
      () => useCachedResource("thread:refresh", load),
      { wrapper: App },
    );
    await waitFor(() => expect(result.current.data).toBe("first"));

    answer = "second";
    act(() => result.current.refresh());
    await waitFor(() => expect(load).toHaveBeenCalledTimes(2));
    // The poll is in flight: the old messages stay, no skeleton.
    expect(result.current.data).toBe("first");
    expect(result.current.loading).toBe(false);

    act(() => release());
    await waitFor(() => expect(result.current.data).toBe("second"));
  });

  it("reload, unlike refresh, empties the region until the answer", async () => {
    let release: () => void = () => {};
    let calls = 0;
    const load = vi.fn(
      () =>
        new Promise<string>((resolve) => {
          calls += 1;
          if (calls === 1) resolve("first");
          else release = () => resolve("second");
        }),
    );
    const { result } = renderHook(
      () => useCachedResource("thread:reload", load),
      { wrapper: App },
    );
    await waitFor(() => expect(result.current.data).toBe("first"));

    act(() => result.current.reload());
    await waitFor(() => expect(result.current.loading).toBe(true));
    expect(result.current.data).toBeNull();
    act(() => release());
    await waitFor(() => expect(result.current.data).toBe("second"));
  });
});
