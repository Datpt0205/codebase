"use client";

import { useEffect, useState } from "react";
import { Button } from "antd";
import { MailOutlined } from "@ant-design/icons";
import { apiClient } from "../lib/session";

/**
 * "Gửi thư thử": the way to the mail sandbox's page, shown
 * only where the API says this stack has one (the team's dev and staging
 * stacks). On the site, UAT and production alike, the API answers off and
 * nothing is drawn: there the mail comes through the people's own flows.
 */
export function TestMailLink() {
  const [enabled, setEnabled] = useState(false);
  useEffect(() => {
    let live = true;
    try {
      apiClient()
        .mailSandbox()
        .then((sandbox) => live && setEnabled(sandbox.enabled))
        .catch(() => undefined);
    } catch {
      // No session yet: nothing to show.
    }
    return () => {
      live = false;
    };
  }, []);
  if (!enabled) return null;
  return (
    <Button href="/test-mail" icon={<MailOutlined aria-hidden />}>
      Gửi thư thử
    </Button>
  );
}
