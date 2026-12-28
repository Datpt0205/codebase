"""When a run is presumed dead, and how a decided one is taken up again.

The window is a policy file of its own rather than a worker's guardrails:
``worker_runs`` is a platform table that every host writes to, so a per-worker
number would leave whichever host loaded a different one disagreeing about the
same rows.
"""

from __future__ import annotations

from pathlib import Path
from typing import Final

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from dw_agent_runtime.registry import ConfigError

_SEMVER_PATTERN = r"^\d+\.\d+\.\d+$"

# How often the runner says a run it drives is alive (`SqlWorkerRunStore.touch`).
RUN_HEARTBEAT_SECONDS: Final = 60.0
# Ten missed beats is the least that is a dead process rather than a slow
# database: a window nearer the beat would settle runs that are merely late.
MIN_STALE_SECONDS: Final = 600

# How long a decision may be recorded before the worker's lane takes its run
# up: the process that recorded it resumes it within milliseconds.
RESUME_GRACE_SECONDS: Final = 60.0
# How many times one pause's decision is taken up before the run ends failed.
RESUME_MAX_ATTEMPTS: Final = 5


def resume_retry_seconds(attempt: int) -> float:
    """The wait after the ``attempt``-th resume that could not finish: one
    minute, doubling, at most an hour."""
    return min(60.0 * 2.0 ** (attempt - 1), 3600.0)


class WorkerRunPolicy(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    schema_version: str = Field(pattern=r"^1\.0$")
    policy_id: str
    policy_version: str = Field(pattern=_SEMVER_PATTERN)
    stale_run_after_seconds: int = Field(ge=MIN_STALE_SECONDS)


def load_worker_run_policy(path: Path) -> WorkerRunPolicy:
    raw = path.read_bytes()
    try:
        return WorkerRunPolicy.model_validate(yaml.safe_load(raw))
    except (yaml.YAMLError, ValidationError) as exc:
        raise ConfigError(f"worker run policy {path.name} invalid: {exc}") from exc
