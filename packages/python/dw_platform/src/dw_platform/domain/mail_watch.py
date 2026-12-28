"""`mail_watch`: how long a person's mail folder may stay quiet.

Every person's Power Automate flow writes their mail into their own folder
of the one drop folder every DW reads (`dw_platform.application.drop_folder`).
Power Automate turns a flow off after 14 days of failures or 90 idle days,
and nothing in DW sees that happen: the lanes keep ticking over a folder
that simply stops filling. A folder with no new file for
``quiet_after_working_hours`` of the tenant's working time is told to the
people who administer its members (`dw_platform.application.mail_folder_watch`).

The number is the tenant's: the platform's version ships in
``configs/policies/mail_watch@<v>.yaml`` and a tenant's own approved
version of key ``mail_watch`` replaces it (`RuleBook.current`), never
another tenant's. Working time is counted in the zone the policy names.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Final, Literal

from pydantic import BaseModel, ConfigDict, Field

from dw_platform.domain.working_hours import WorkingHours

POLICY_ID: Final = "mail_watch"

_FROZEN = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)


class MailWatchPolicy(BaseModel):
    model_config = _FROZEN

    policy_id: Literal["mail_watch"]
    version: str = Field(pattern=r"^\d+\.\d+\.\d+$")
    quiet_after_working_hours: int = Field(
        ge=1,
        le=168,
        description=(
            "Báo quản trị khi thư mục thư của một người không có thư mới sau chừng ấy giờ làm việc."
        ),
    )
    working_hours: WorkingHours

    @property
    def ref(self) -> str:
        return f"{self.policy_id}@{self.version}"

    def quiet(self, since: datetime, now: datetime) -> bool:
        """Whether a folder with nothing new since ``since`` has been quiet,
        at ``now``, for the working time this policy allows."""
        allowed = timedelta(hours=self.quiet_after_working_hours)
        return self.working_hours.worked(since, now, enough=allowed) >= allowed
