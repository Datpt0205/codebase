"""The served model's name (DW_ONPREM_MODEL_NAME).

Compose forwards it unset as an empty string on every site but the customer site, so
the API must read "" as unset (the profile's name) rather than refuse to
start: 2026-12-20, the staging server's and the staging server's API restarted on it.
"""

from __future__ import annotations

import pytest

from dw_api.bootstrap.models import model_provider_config
from dw_api.settings import ApiSettings

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    ("env", "expected"), [("", None), ("served-file.gguf", "served-file.gguf")]
)
def test_an_empty_name_is_the_profiles(
    monkeypatch: pytest.MonkeyPatch, env: str, expected: str | None
) -> None:
    monkeypatch.setenv("DW_ONPREM_MODEL_NAME", env)
    assert model_provider_config(ApiSettings()).onprem_model_name == expected
