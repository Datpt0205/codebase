"""`approval_followups`: when a pending approval is reminded, and when it is
taken further up.

A pending approval nobody decides parks whatever waits on it. After
``remind_after_hours`` of the tenant's working time the people who may
decide it are reminded; after ``escalate_after_hours`` their managers are
told (`dw_platform.application.approval_followups`). Each approval type may
have its own pair, by the longest type prefix listed (``by_prefix``, as
`ApproveAndResumeService.decision_guards` match), and ``default`` for the
rest.

The numbers are the tenant's: the platform's version ships in
``configs/policies/approval_followups@<v>.yaml`` and a tenant's own approved
version of key ``approval_followups`` replaces it (`RuleBook.current`), never
another tenant's. Working time is counted in the zone the policy names, and a
notice is only delivered inside it.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime, timedelta
from enum import StrEnum
from typing import Annotated, Final, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from dw_platform.domain.working_hours import WorkingHours

POLICY_ID: Final = "approval_followups"

_FROZEN = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)

# An approval type, or the start of one (`purchasing.`, `sales.rules`).
TypePrefix = Annotated[
    str, StringConstraints(min_length=1, max_length=64, pattern=r"^[a-z][a-z0-9_]*(\.[a-z0-9_]*)*$")
]


class Stage(StrEnum):
    """What a pending approval is owed: the deciders reminded, then their
    managers told. The values are `platform.approval_notices.stage`'s."""

    REMIND = "remind"
    ESCALATE = "escalate"


class FollowupTiming(BaseModel):
    model_config = _FROZEN

    remind_after_hours: int = Field(
        ge=1,
        le=168,
        description="Nhắc người có quyền quyết khi yêu cầu chờ chừng ấy giờ làm việc.",
    )
    escalate_after_hours: int = Field(
        ge=1,
        le=336,
        description=(
            "Báo lên quản lý của người có quyền quyết khi yêu cầu chờ chừng ấy giờ làm việc;"
            " lớn hơn số giờ nhắc."
        ),
    )

    @model_validator(mode="after")
    def _escalate_after_remind(self) -> Self:
        if self.escalate_after_hours <= self.remind_after_hours:
            raise ValueError("escalate_after_hours must be more than remind_after_hours")
        return self


class ApprovalFollowupsPolicy(BaseModel):
    model_config = _FROZEN

    policy_id: Literal["approval_followups"]
    version: str = Field(pattern=r"^\d+\.\d+\.\d+$")
    default: FollowupTiming
    by_prefix: Mapping[TypePrefix, FollowupTiming] = Field(default_factory=dict, max_length=50)
    working_hours: WorkingHours

    @property
    def ref(self) -> str:
        return f"{self.policy_id}@{self.version}"

    def timing(self, approval_type: str) -> FollowupTiming:
        """The pair for ``approval_type``: its longest listed prefix, else
        the default."""
        matches = [prefix for prefix in self.by_prefix if approval_type.startswith(prefix)]
        return self.by_prefix[max(matches, key=len)] if matches else self.default

    def owed(self, approval_type: str, since: datetime, now: datetime) -> tuple[Stage, ...]:
        """The stages an approval of ``approval_type`` pending since ``since``
        has reached at ``now``, in working time; told or not."""
        timing = self.timing(approval_type)
        enough = timedelta(hours=timing.escalate_after_hours)
        worked = self.working_hours.worked(since, now, enough=enough)
        reached: list[Stage] = []
        if worked >= timedelta(hours=timing.remind_after_hours):
            reached.append(Stage.REMIND)
        if worked >= enough:
            reached.append(Stage.ESCALATE)
        return tuple(reached)

    def head_start_over(self, approval_type: str, reminded_at: datetime, now: datetime) -> bool:
        """Whether deciders reminded at ``reminded_at`` have had the working
        time between the two stages to act before anyone above is told. An
        approval already past both when first reminded (raised before a
        deploy, an outage, hours a tenant shortened) still gives them that
        long, so an escalation is never their first news."""
        timing = self.timing(approval_type)
        gap = timedelta(hours=timing.escalate_after_hours - timing.remind_after_hours)
        return self.working_hours.worked(reminded_at, now, enough=gap) >= gap
