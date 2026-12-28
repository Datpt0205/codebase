"""The ingest lane runs on the lease, heartbeat and job timeout the settings name.

`DW_WORKER_INGEST_LEASE_SECONDS`, `..._HEARTBEAT_SECONDS` and
`..._JOB_TIMEOUT_SECONDS` were declared, validated against each other and read
by nothing: `build_registry` built the lane on `dw_knowledge.ingest_jobs`'
defaults, so a site that raised the timeout for a long recording still cut it
at forty-five minutes (reachability audit 2026-12-01).
"""

from __future__ import annotations

from typing import Any

import pytest

from dw_worker import main

pytestmark = pytest.mark.unit


def test_the_ingest_lane_is_built_with_the_configured_lease_heartbeat_and_timeout(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from test_worker import bare_settings

    seen: dict[str, Any] = {}

    def capture(_components: object, **kwargs: Any) -> Any:
        seen.update(kwargs)

        async def consume() -> None:
            return None

        return consume

    monkeypatch.setattr(main, "build_ingest_consumer", capture)
    registry = main.build_registry(
        bare_settings(
            database_url="postgresql+asyncpg://dw:dw@localhost/dw",
            s3_endpoint_url="http://localhost:9000",
            ingest_lease_seconds=1200,
            ingest_heartbeat_seconds=90.0,
            ingest_job_timeout_seconds=9000.0,
            ingest_batch_size=2,
        )
    )

    assert "ingest" in registry.all()
    assert seen == {
        "batch_size": 2,
        "lease_seconds": 1200,
        "heartbeat_seconds": 90.0,
        "job_timeout_seconds": 9000.0,
    }
