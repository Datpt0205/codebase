"""Web Push is on where the deployment has a VAPID key.

Compose forwards an unset `DW_WEB_PUSH_ENABLED` as an empty string, so the
API must read "" as unset (on where the key is set) rather than refuse to
start on it; `true`/`false` still decide. The worker reads the same switch
(`apps/worker/tests/unit/test_worker_web_push_settings.py`).
"""

from __future__ import annotations

import pytest

from dw_api.settings import ApiSettings
from dw_platform.adapters.web_push import new_vapid_private_key

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(("env", "expected"), [("", None), ("true", True), ("false", False)])
def test_the_switch_reads_empty_as_unset(
    monkeypatch: pytest.MonkeyPatch, env: str, expected: bool | None
) -> None:
    monkeypatch.setenv("DW_WEB_PUSH_ENABLED", env)
    assert ApiSettings().web_push_enabled is expected


def test_unset_with_a_key_pushes_and_without_one_does_not(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DW_WEB_PUSH_ENABLED", raising=False)
    without = ApiSettings(web_push_vapid_private_key="", web_push_subject="")
    assert without.web_push_sender() is None

    keyed = ApiSettings(
        web_push_vapid_private_key=new_vapid_private_key(), web_push_subject="mailto:a@b.c"
    )
    assert keyed.web_push_sender() is not None
    assert (
        ApiSettings(
            web_push_enabled=False,
            web_push_vapid_private_key=new_vapid_private_key(),
            web_push_subject="mailto:a@b.c",
        ).web_push_sender()
        is None
    )
