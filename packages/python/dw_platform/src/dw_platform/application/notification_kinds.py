"""The kinds of notice the platform itself sends, each
the `source_key` prefix its sender builds. The web words each by its code
(`apps/web/lib/notification-kinds.ts`)."""

from __future__ import annotations

from typing import Final

from dw_platform.domain.approval_followups import Stage
from dw_platform.domain.notification_preferences import NotificationKind

PLATFORM_NOTIFICATION_KINDS: Final[tuple[NotificationKind, ...]] = (
    # An approval waiting on its deciders (`approval_followups`), and one
    # handed to a colleague (`approval_handover`): theirs to decide. The
    # escalation tells their managers, whose decision it is not.
    NotificationKind(f"platform.approval.{Stage.REMIND.value}", "approval"),
    NotificationKind(f"platform.approval.{Stage.ESCALATE.value}"),
    NotificationKind("platform.approval.nominated", "approval"),
    NotificationKind("platform.outbox.exhausted"),
    NotificationKind("platform.mail_folder.quiet"),
    NotificationKind("platform.mail_folder.back"),
)
