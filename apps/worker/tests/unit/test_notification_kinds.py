"""Every kind of notice the platform sends is declared, so a person can choose
about it on their profile. The senders build their keys in their own code and
the declarations are typed beside them; this reads the senders' source for
every key prefix and fails on one no declaration names. A context adds its own
source root and its own kinds here when it registers them at the seams.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from dw_kernel.ports import SystemClock
from dw_platform.application.notification_kinds import PLATFORM_NOTIFICATION_KINDS
from dw_platform.domain.approval_followups import Stage
from dw_worker.main import notification_preferences

pytestmark = pytest.mark.unit

REPO = Path(__file__).resolve().parents[4]
SENDERS = (REPO / "packages/python/dw_platform/src",)
_LITERAL = re.compile(r"\"(platform\.[a-z0-9_.]+):")
# An f-string whose part before the first `:` interpolates something.
_VARIABLE = re.compile(r"f\"(platform\.[^\":]*\{[^\":]*):")
# Each such prefix, as the sender writes it, and the kinds it can build.
_EXPANSIONS: dict[str, frozenset[str]] = {
    "platform.approval.{stage.value}": frozenset(f"platform.approval.{s.value}" for s in Stage),
}


def _declared() -> set[str]:
    preferences = notification_preferences(
        None,  # type: ignore[arg-type]
        SystemClock(),
        [PLATFORM_NOTIFICATION_KINDS],
    )
    return {kind.code for kind in preferences.kinds}


def _found(pattern: re.Pattern[str]) -> set[str]:
    return {
        match
        for root in SENDERS
        for path in root.rglob("*.py")
        for match in pattern.findall(path.read_text(encoding="utf-8"))
    }


def test_every_literal_key_prefix_the_senders_build_is_a_declared_kind() -> None:
    found = _found(_LITERAL)
    assert "platform.outbox.exhausted" in found, "the scan missed a key it should see"
    assert found - _declared() == set()


def test_every_key_prefix_built_from_a_variable_is_expanded_and_declared() -> None:
    assert _found(_VARIABLE) == set(_EXPANSIONS), "a new variable-built key: expand it above"
    assert frozenset().union(*_EXPANSIONS.values()) - _declared() == set()
