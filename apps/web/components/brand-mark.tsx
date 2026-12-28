"use client";

import { Icon } from "@dw/ui";
import { Avatar, theme, Typography } from "antd";

/** The logo and the product the bar is: "Digital Worker", the product on
 * the line under it (the Indigo sidebar's brand, 200px wide). */
export function BrandMark({ product }: { product?: string }) {
  const { token } = theme.useToken();
  return (
    <span className="flex min-w-0 items-center gap-2">
      <Avatar
        shape="square"
        size={28}
        icon={<Icon name="logo" />}
        className="shrink-0"
        style={{
          backgroundColor: token.colorPrimary,
          borderRadius: token.borderRadius,
        }}
      />
      <span className="hidden min-w-0 flex-col items-start leading-tight sm:flex">
        <Typography.Text strong style={{ fontSize: token.fontSizeHeading4 }}>
          Digital Worker
        </Typography.Text>
        {product ? (
          <Typography.Text type="secondary" ellipsis className="max-w-full">
            {product}
          </Typography.Text>
        ) : null}
      </span>
    </span>
  );
}
