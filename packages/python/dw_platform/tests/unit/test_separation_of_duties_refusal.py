"""The database's separation-of-duties refusal, as the 409 a person reads.

The trigger names the broken rule as the constraint and puts the rule's
description in DETAIL. The description is the
sentence the screen shows (UAT, 2026-12-07): the members screen draws the
server's message, so an English one there is a refusal nobody understands.
Shaped as SQLAlchemy raises it over asyncpg, as `test_integrity.py` does; the
real trigger is driven by `test_membership_admin.py` (integration).
"""

from __future__ import annotations

import pytest
from sqlalchemy.exc import IntegrityError

from dw_platform.adapters.persistence.separation_of_duties import (
    separation_of_duties_conflict,
)

pytestmark = pytest.mark.unit

_RULE = "sod_sales_price_vs_member_admin"
_DESCRIPTION = (
    "Quản trị thành viên (platform.members.write) và xem giá bán (sales.price.read)"
    " không cùng một người: IT không phải Sales."
)


class _DriverError(Exception):
    def __init__(self, constraint_name: str | None, detail: str | None) -> None:
        super().__init__("separation of duties")
        self.constraint_name = constraint_name
        self.detail = detail


def _refused(constraint_name: str | None, detail: str | None) -> IntegrityError:
    orig = Exception("separation of duties")
    orig.__cause__ = _DriverError(constraint_name, detail)
    return IntegrityError("INSERT ...", {}, orig)


def test_the_refusal_reads_the_rules_own_description() -> None:
    conflict = separation_of_duties_conflict(_refused(_RULE, _DESCRIPTION))

    assert conflict is not None
    assert conflict.message == _DESCRIPTION
    assert conflict.details == {"rule": _RULE, "reason": _DESCRIPTION}


def test_a_refusal_without_a_description_still_says_what_it_is() -> None:
    conflict = separation_of_duties_conflict(_refused(_RULE, None))

    assert conflict is not None
    assert "tách nhiệm" in conflict.message


def test_another_constraint_is_not_a_separation_of_duties_refusal() -> None:
    assert separation_of_duties_conflict(_refused("uq_memberships_scope_user", "x")) is None
