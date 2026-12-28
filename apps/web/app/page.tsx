"use client";

import Link from "next/link";
import { Card, Flex, Typography } from "antd";
import { HomeOutlined } from "@ant-design/icons";
import { PageHeader, RegionState } from "@dw/ui";
import { MyWorkList } from "../components/my-work";
import { useAuth } from "../lib/auth/auth-context";
import { NAV } from "../lib/nav/registry";
import { menuPages, visibleNav } from "../lib/nav/visibility";

/**
 * The platform landing page.
 *
 * A bounded context owns its own home screen; this one only points at the
 * pages on the signed-in person's own menu, read from the menu's list
 * (`menuPages`) — so a page added to the registry appears here too, and
 * nothing here can offer a link the sidebar leaves off.
 *
 * Above them, "Việc của tôi" across every DW: what each context
 * and the approvals wait on this person for, each row linking into its own page.
 */
export default function HomePage() {
  const auth = useAuth();
  const { displayName, active } = auth;
  const visible = visibleNav(NAV, auth);

  const destinations = menuPages(visible, auth).filter(
    (item) => item.href !== "/",
  );
  const greeting = displayName ? `Xin chào, ${displayName}` : "Xin chào";

  return (
    <div className="mx-auto max-w-5xl">
      <PageHeader
        icon={<HomeOutlined />}
        title={greeting}
        subtitle={
          active
            ? `Bạn đang làm việc trong ${active.workspaceName}. Mọi lượt chạy, quyết định và thao tác ở đây đều thuộc không gian làm việc này.`
            : "Hãy chọn một không gian làm việc để bắt đầu."
        }
      />
      {active ? (
        <div className="mb-4">
          <MyWorkList />
        </div>
      ) : null}
      {destinations.length === 0 && (
        <RegionState
          kind="empty"
          title="Chưa có mục nào cho bạn"
          description="Vai của bạn chưa có quyền ở khu vực nào của không gian làm việc này. Hãy nhờ quản trị viên cấp quyền."
        />
      )}
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
        {destinations.map((item) => {
          const Icon = item.icon;
          return (
            <Link key={item.href} href={item.href} className="block">
              <Card hoverable size="small" className="h-full">
                <Flex vertical gap={6}>
                  <Typography.Text strong>
                    <Icon aria-hidden /> {item.label}
                  </Typography.Text>
                  <Typography.Text type="secondary">
                    {item.hint}
                  </Typography.Text>
                </Flex>
              </Card>
            </Link>
          );
        })}
      </div>
    </div>
  );
}
