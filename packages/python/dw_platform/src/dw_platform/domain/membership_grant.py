"""A permission set given to a member for a time, while someone is away
(option A).

A member admin gives a colleague one set of the catalogue from one instant to
another; the colleague decides as themselves. Nothing expires a grant: it is
read by date wherever scopes resolve (`in_force`), so a grant past its end, or
not yet begun, or revoked, gives nothing, with no lane to run late.

Two fixed exclusions live where the decision is made, not here: a
`erp_write.*` approval is decided only on the decider's own standing scopes
(`authorization.holds_stamped_scope`), and a strict type still refuses the
person who made what is decided (`ApproveAndResumeService`).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Final, Literal

from dw_kernel.errors import DomainError

# The longest a grant may run. The table's CHECK says the same
# (`ck_membership_grants_window`, migration 192ddc1e66ff); a test holds the two
# together.
MAX_GRANT_SPAN: Final = timedelta(days=90)
# The table's CHECK on `reason` (`char_length` 1..500).
REASON_MAX: Final = 500

GrantState = Literal["upcoming", "active", "ended", "revoked"]


@dataclass(frozen=True, slots=True)
class GrantWindow:
    """From ``valid_from`` (inclusive) to ``valid_until`` (exclusive)."""

    valid_from: datetime
    valid_until: datetime

    def in_force(self, at: datetime) -> bool:
        """Whether the window holds ``at``: the one reading of a grant's dates."""
        return self.valid_from <= at < self.valid_until

    def state(self, at: datetime, *, revoked: bool) -> GrantState:
        if revoked:
            return "revoked"
        if at < self.valid_from:
            return "upcoming"
        return "active" if self.in_force(at) else "ended"


def new_window(valid_from: datetime, valid_until: datetime, *, now: datetime) -> GrantWindow:
    """A window an admin may give: aware instants, the end after the start and
    still ahead, at most `MAX_GRANT_SPAN` long. A start in the past is the
    moment of granting (a grant does not reach back)."""
    if valid_from.tzinfo is None or valid_until.tzinfo is None:
        raise DomainError("Thời gian cấp quyền tạm phải kèm múi giờ.")
    start = max(valid_from, now)
    if valid_until <= start:
        raise DomainError("Quyền tạm phải kết thúc sau lúc bắt đầu và sau thời điểm hiện tại.")
    if valid_until - start > MAX_GRANT_SPAN:
        raise DomainError(
            f"Quyền tạm kéo dài tối đa {MAX_GRANT_SPAN.days} ngày.",
            details={"max_days": MAX_GRANT_SPAN.days},
        )
    return GrantWindow(valid_from=start, valid_until=valid_until)


def grant_reason(raw: str) -> str:
    """The reason as stored: trimmed, not blank, at most `REASON_MAX`."""
    reason = raw.strip()
    if not reason:
        raise DomainError("Cần ghi lý do cấp quyền tạm.")
    if len(reason) > REASON_MAX:
        raise DomainError(f"Lý do tối đa {REASON_MAX} ký tự.")
    return reason
