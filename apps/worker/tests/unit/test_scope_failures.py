"""A lane whose pass fails still says so, or `run_worker` records a clean tick
and the stale-lane alert never fires for a lane that fails every time."""

from __future__ import annotations

import pytest

from dw_worker.consumers.retention import build_retention_consumer

pytestmark = pytest.mark.unit


async def test_a_retention_pass_that_fails_is_not_swallowed() -> None:
    """The `partitions` lane is built this way; its failure sends rows into the
    DEFAULT partition, so it must not read as a clean tick."""

    class _Prune:
        async def prune(self) -> None:
            raise RuntimeError("lock timeout")

    with pytest.raises(RuntimeError, match="lock timeout"):
        await build_retention_consumer(_Prune())()
