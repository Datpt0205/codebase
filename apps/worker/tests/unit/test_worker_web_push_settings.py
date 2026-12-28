"""Web Push is on where the deployment has a VAPID key:
the worker reads the switch as the API does
(`apps/api/tests/unit/test_api_web_push_settings.py`)."""

from __future__ import annotations

import pytest

from dw_platform.adapters.web_push import new_vapid_private_key
from dw_worker.settings import WorkerSettings

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(("env", "expected"), [("", None), ("true", True), ("false", False)])
def test_the_switch_reads_empty_as_unset(
    monkeypatch: pytest.MonkeyPatch, env: str, expected: bool | None
) -> None:
    monkeypatch.setenv("DW_WEB_PUSH_ENABLED", env)
    assert WorkerSettings().web_push_enabled is expected


def test_unset_with_a_key_pushes_and_without_one_does_not(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DW_WEB_PUSH_ENABLED", raising=False)
    assert WorkerSettings(web_push_vapid_private_key="").web_push_sender() is None
    keyed = WorkerSettings(
        web_push_vapid_private_key=new_vapid_private_key(), web_push_subject="mailto:a@b.c"
    )
    assert keyed.web_push_sender() is not None
