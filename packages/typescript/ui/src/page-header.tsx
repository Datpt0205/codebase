"use client";

import type { ReactNode } from "react";
import { Breadcrumb, Flex, Typography, theme } from "antd";
import { InfoTip } from "./info-tip";

export interface PageHeaderCrumb {
  /** The app passes its router's link here; the shell imports no framework. */
  title: ReactNode;
}

export interface PageHeaderProps {
  /** The page's one `<h1>`. */
  title: ReactNode;
  subtitle?: ReactNode;
  /** Shown before the title, e.g. the page's icon. */
  icon?: ReactNode;
  /**
   * Right of the title from `md` when both fit, else on their own line under
   * it: the room is the header's own, which the docked chat narrows without
   * the window changing.
   */
  actions?: ReactNode;
  /** Where the page sits, in a `nav` named "Vị trí". */
  breadcrumb?: PageHeaderCrumb[];
  /** Status tags above the title. */
  tags?: ReactNode;
  /**
   * How the page works, opened from a "?" beside the title: an explanation
   * the person does not need to act, kept off the first screenful.
   */
  help?: ReactNode;
}

/**
 * The head of every page: breadcrumb, tags, one `<h1>`, a subtitle and the
 * page's actions. Sizes and colours come from the theme's tokens, so a
 * product's theme restyles every page at once.
 */
export function PageHeader({
  title,
  subtitle,
  icon,
  actions,
  breadcrumb,
  tags,
  help,
}: PageHeaderProps) {
  const { token } = theme.useToken();
  return (
    // The title's column grows from 16rem and never shrinks under it while
    // the actions share its line: with the actions kept whole (`shrink-0`)
    // the title had what they left, and "Hộp thư" stood one letter a line
    // (992 px). Without the room, the actions wrap under it.
    <div className="mb-3 flex flex-col gap-2 md:flex-row md:flex-wrap md:items-end md:justify-between md:gap-x-4">
      <Flex vertical gap={2} className="min-w-0 md:grow md:basis-64">
        {breadcrumb && breadcrumb.length > 0 && (
          // antd's Breadcrumb is itself the <nav>; it gets the name.
          <Breadcrumb
            aria-label="Vị trí"
            items={breadcrumb.map((crumb) => ({ title: crumb.title }))}
          />
        )}
        {tags && (
          <Flex wrap gap={6}>
            {tags}
          </Flex>
        )}
        <Flex align="center" gap={4} className="min-w-0">
          <h1
            className="m-0 flex min-w-0 items-center gap-2 break-words"
            style={{
              // The page title: 18px (Indigo Pulse's title role).
              fontSize: token.fontSizeHeading1,
              lineHeight: token.lineHeightHeading1,
              fontWeight: token.fontWeightStrong,
              color: token.colorText,
            }}
          >
            {icon && (
              <span aria-hidden className="inline-flex shrink-0">
                {icon}
              </span>
            )}
            <span className="min-w-0">{title}</span>
          </h1>
          {help ? (
            <InfoTip
              label={`Giải thích trang ${typeof title === "string" ? title : ""}`.trim()}
            >
              {help}
            </InfoTip>
          ) : null}
        </Flex>
        {subtitle && (
          <Typography.Paragraph
            type="secondary"
            className="!mb-0"
            style={{ fontSize: token.fontSizeSM }}
          >
            {subtitle}
          </Typography.Paragraph>
        )}
      </Flex>
      {actions && (
        <Flex wrap gap="small" align="center" className="min-w-0">
          {actions}
        </Flex>
      )}
    </div>
  );
}
