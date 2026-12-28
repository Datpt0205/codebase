import asyncio
import time
from pathlib import Path

import pytest

from dw_observability.metrics import DW_LANE_INTERVAL_SECONDS, DW_LANE_LAST_OK_TIMESTAMP_SECONDS
from dw_observability.telemetry import NullTelemetry, RecordingTelemetry
from dw_worker.consumers import ConsumerRegistry
from dw_worker.health import beat, is_alive
from dw_worker.main import build_registry, run_worker
from dw_worker.settings import WorkerSettings
from dw_worker.watchdog import SILENCE_LIMIT_SECONDS

pytestmark = pytest.mark.unit


def test_heartbeat_roundtrip(tmp_path: Path) -> None:
    hb = tmp_path / "heartbeat"
    beat(hb)
    assert is_alive(hb, max_age_seconds=10)
    assert not is_alive(tmp_path / "missing", max_age_seconds=10)


def test_registry_rejects_duplicates_and_blank_names() -> None:
    registry = ConsumerRegistry()

    async def consumer() -> None: ...

    registry.register("outbox", consumer)
    with pytest.raises(ValueError, match="already registered"):
        registry.register("outbox", consumer)
    with pytest.raises(ValueError, match="blank"):
        registry.register("  ", consumer)


async def test_worker_runs_consumers_and_shuts_down(tmp_path: Path) -> None:
    settings = WorkerSettings(
        heartbeat_file=tmp_path / "hb",
        heartbeat_interval_seconds=0.05,
        poll_interval_seconds=0.05,
    )
    registry = ConsumerRegistry()
    calls = 0

    async def counting_consumer() -> None:
        nonlocal calls
        calls += 1

    registry.register("counter", counting_consumer)
    shutdown = asyncio.Event()

    worker_task = asyncio.create_task(
        run_worker(settings, registry, shutdown, telemetry=NullTelemetry())
    )
    await asyncio.sleep(0.3)
    shutdown.set()
    await asyncio.wait_for(worker_task, timeout=2)

    assert calls >= 2, "consumer should run repeatedly"
    assert is_alive(settings.heartbeat_file, max_age_seconds=5)


async def test_failing_consumer_does_not_kill_worker(tmp_path: Path) -> None:
    settings = WorkerSettings(
        heartbeat_file=tmp_path / "hb",
        heartbeat_interval_seconds=0.05,
        poll_interval_seconds=0.05,
    )
    registry = ConsumerRegistry()

    async def broken_consumer() -> None:
        raise RuntimeError("boom")

    registry.register("broken", broken_consumer)
    shutdown = asyncio.Event()
    worker_task = asyncio.create_task(
        run_worker(settings, registry, shutdown, telemetry=NullTelemetry())
    )
    await asyncio.sleep(0.3)
    assert not worker_task.done(), "worker must survive consumer failures"
    shutdown.set()
    await asyncio.wait_for(worker_task, timeout=2)


async def _run_briefly(registry: ConsumerRegistry, tmp_path: Path) -> RecordingTelemetry:
    settings = WorkerSettings(
        heartbeat_file=tmp_path / "hb",
        heartbeat_interval_seconds=0.05,
        poll_interval_seconds=0.05,
    )
    telemetry = RecordingTelemetry()
    shutdown = asyncio.Event()
    task = asyncio.create_task(run_worker(settings, registry, shutdown, telemetry=telemetry))
    await asyncio.sleep(0.3)
    shutdown.set()
    await asyncio.wait_for(task, timeout=2)
    return telemetry


def _last_ok(telemetry: RecordingTelemetry, lane: str) -> list[float]:
    return [
        float(value)
        for name, value, labels in telemetry.gauges
        if name == DW_LANE_LAST_OK_TIMESTAMP_SECONDS and labels == {"lane": lane}
    ]


async def test_a_clean_tick_moves_the_lanes_last_ok_and_a_failing_one_does_not(
    tmp_path: Path,
) -> None:
    """Sales ticket 84: the gauge `DwLaneStale` reads. A lane is seeded with
    the start time once, then moved only by a tick that returned cleanly."""
    registry = ConsumerRegistry()

    async def fine() -> None: ...

    async def broken() -> None:
        raise RuntimeError("boom")

    registry.register("fine", fine)
    registry.register("broken", broken, interval_seconds=0.05)
    started = time.time()
    telemetry = await _run_briefly(registry, tmp_path)

    fine_ticks = _last_ok(telemetry, "fine")
    assert len(fine_ticks) >= 3, "seeded once, then once per clean tick"
    assert fine_ticks == sorted(fine_ticks) and fine_ticks[0] >= started
    assert len(_last_ok(telemetry, "broken")) == 1, "only the seed: no tick was clean"
    assert (DW_LANE_INTERVAL_SECONDS, 0.05, {"lane": "broken"}) in telemetry.gauges


async def test_a_tick_that_never_returns_leaves_the_lane_at_its_seed(tmp_path: Path) -> None:
    """A hung lane (a stalled share under the drop folder) records nothing."""
    registry = ConsumerRegistry()

    async def hung() -> None:
        await asyncio.Event().wait()

    registry.register("hung", hung)
    telemetry = await _run_briefly(registry, tmp_path)
    assert len(_last_ok(telemetry, "hung")) == 1


def bare_settings(**overrides: object) -> WorkerSettings:
    """Settings with every lane's infra explicitly absent.

    Stated rather than defaulted because these fields read plain environment
    variables (``S3_ENDPOINT_URL``, ``LANGFUSE_ENABLED``, …): a developer shell
    with a dev stack exported would otherwise decide what this process wires.
    """
    absent: dict[str, object] = {
        "database_url": None,
        "s3_endpoint_url": None,
        "qdrant_url": None,
        "langfuse_enabled": False,
        "otel_endpoint": None,
        "sales_demo_tenant_id": None,
        "sales_demo_workspace_id": None,
        "sales_inbox_lane": True,
        "mail_drop_dir": None,
        "sales_outbox_dir": None,
        "fsodw2ccdc_mail_drop_dir": None,
        "purchasing_dir": None,
    }
    absent.update(overrides)
    return WorkerSettings(**absent)  # type: ignore[arg-type]


def test_a_host_with_no_infrastructure_wires_no_lane() -> None:
    """Every lane is conditional, so the heartbeat-only worker is a real shape."""
    assert set(build_registry(bare_settings()).all()) == set()


def test_only_the_platform_lanes_are_wired() -> None:
    """The lanes a database alone is enough for, and no more.

    The outbox, and retention twice. Retention joined the platform set the day
    memory got a lifecycle: `memory.items` is a platform table, so the platform
    is what expires it — a context adds its own rules on top rather than owning
    the only ones. Ingest still needs object storage. The reaper has the
    platform's own runs to settle wherever there is a database.

    Two retention lanes and not one because memory and knowledge expire on
    different terms and a pass that failed would otherwise take the other's work
    down with it. They read ONE policy file, which is the part that matters: a
    build where the two halves of a compliance commitment disagreed is the
    failure this split would otherwise invite. `partitions` reads the same file
    but only ever creates ahead of need, never deletes, so it carries none of
    that risk.

    `spend_guard_retention` is the fifth, and reads no policy file at all —
    unlike audit/memory/knowledge, its window answers no compliance question,
    so it is a technical constant in code, not a term in
    `retention@1.8.0.yaml` (see `SqlSpendGuardRetention`'s docstring).
    `notifications_retention` is the sixth, on the same footing: the in-app
    inbox's 90 days live in `platform.prune_notifications()` itself, and
    `push_subscriptions_retention` beside it: a Web Push subscription the
    portal stopped renewing goes after the 90 days of
    `platform.prune_push_subscriptions()`, wired whether or not pushes are on.
    `checkpoint_retention` is the seventh, and reads the policy file again:
    a checkpoint holds a conversation verbatim, so how long it stays is a
    compliance answer like memory's (`checkpoints` in the same file).
    `channel_deliveries_retention` is the eighth: notifications pushed (or
    not), 90 days and never a pending one, the database's constant
    (`platform.prune_channel_deliveries()`). Wired with pushes off too: rows
    are queued for anyone subscribed whether or not this host sends.
    `outbox_alarms` tells a tenant's administrators of an outbox event that
    spent its attempts, wherever the outbox runs.

    `approval_followups` reminds who may decide a pending approval and takes
    it further up: every context's approvals are rows of
    the platform's table, so a database is all it needs.

    Naming the whole set is the point: a context's lane arriving in this process
    becomes a visible change rather than a silent one.
    """
    settings = bare_settings(database_url="postgresql+asyncpg://dw:dw@localhost/dw")
    assert set(build_registry(settings).all()) == {
        "outbox",
        "outbox_alarms",
        "retention",
        "retention_knowledge",
        "partitions",
        "spend_guard_retention",
        "notifications_retention",
        "push_subscriptions_retention",
        "checkpoint_retention",
        "channel_deliveries_retention",
        "approval_followups",
        "reaper",
    }


def test_an_ingest_job_may_be_silent_for_as_long_as_its_own_timeout() -> None:
    """Its timeout is a setting and may be hours: the watchdog's limit stays
    past it, or a big file would restart the worker."""
    registry = build_registry(
        bare_settings(
            database_url="postgresql+asyncpg://dw:dw@localhost/dw",
            s3_endpoint_url="http://localhost:9000",
            qdrant_url="http://localhost:6333",
            ingest_job_timeout_seconds=21600,
        )
    )
    assert registry.silence_for("ingest", 0) == SILENCE_LIMIT_SECONDS + 21600
    assert registry.silence_for("sales_processing", 7) == 7


def test_the_offboarding_lane_needs_object_storage_too_not_just_a_database() -> None:
    """Unlike every lane above, a database alone is not enough for this one:
    export/purge touch three buckets and the vector index alongside Postgres,
    so it stays unregistered — not half-wired against infra that is not
    there — until `s3_endpoint_url` is set too."""
    db_only = bare_settings(database_url="postgresql+asyncpg://dw:dw@localhost/dw")
    assert "offboarding" not in build_registry(db_only).all()

    db_and_s3 = bare_settings(
        database_url="postgresql+asyncpg://dw:dw@localhost/dw",
        s3_endpoint_url="http://localhost:9000",
    )
    assert "offboarding" in build_registry(db_and_s3).all()


def test_the_retention_lanes_that_delete_stored_files_need_object_storage() -> None:
    """Retention 1.8.0: offboarding export bundles past their term, and
    superseded document versions beyond the kept count. Both delete a file in
    object storage as well as rows, so neither runs half-wired on a host
    without it; with it, both run hourly like every retention lane."""
    from dw_worker.consumers.retention import INTERVAL_SECONDS

    lanes = {"offboarding_exports_retention", "retention_knowledge_versions"}
    db_only = bare_settings(database_url="postgresql+asyncpg://dw:dw@localhost/dw")
    assert lanes.isdisjoint(build_registry(db_only).all())

    registry = build_registry(
        bare_settings(
            database_url="postgresql+asyncpg://dw:dw@localhost/dw",
            s3_endpoint_url="http://localhost:9000",
        )
    )
    assert lanes <= set(registry.all())
    for lane in lanes:
        assert registry.interval_for(lane, 1.0) == INTERVAL_SECONDS


def test_the_pinned_retention_policy_promises_only_classes_code_can_assign() -> None:
    """A memory class nothing can put on a row is a promise in a compliance
    file that the code does not keep (`failure-modes.md` #1). `sensitive`,
    `ephemeral` and `legal_hold` were exactly that until 1.5.0; a class comes
    back together with the path that assigns it, and this goes red until then.

    Equality, so the other direction holds too: the class the service writes
    has a term in the file the sweep reads.
    """
    from dw_memory.service import RETENTION_CLASS
    from dw_platform.retention_policy import load_retention_policy
    from dw_worker.main import RETENTION_POLICY_PATH

    assert set(load_retention_policy(RETENTION_POLICY_PATH).classes) == {RETENTION_CLASS}


def test_the_web_push_lane_needs_pushes_on_and_runs_on_its_own_cadence(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Wired with a database and a VAPID key; thirty seconds unless configured."""
    from dw_platform.adapters.web_push import new_vapid_private_key

    monkeypatch.delenv("DW_WORKER_CHANNEL_DELIVERY_INTERVAL_SECONDS", raising=False)
    db = "postgresql+asyncpg://dw:dw@localhost/dw"
    assert "web_push_delivery" not in build_registry(bare_settings(database_url=db)).all()

    push = {
        "web_push_enabled": True,
        "web_push_vapid_private_key": new_vapid_private_key(),
        "web_push_subject": "mailto:ops@example.com",
    }
    on = build_registry(bare_settings(database_url=db, **push))
    assert on.interval_for("web_push_delivery", 1.0) == 30.0

    quick = build_registry(
        bare_settings(database_url=db, channel_delivery_interval_seconds=5, **push)
    )
    assert quick.interval_for("web_push_delivery", 1.0) == 5.0


def test_the_approval_reminders_run_wherever_a_database_is() -> None:
    """The platform's lane runs every 15 minutes wherever a database is, and
    follows every approval type."""
    db = "postgresql+asyncpg://dw:dw@localhost/dw"
    registry = build_registry(bare_settings(database_url=db))
    assert "approval_followups" in registry.all()
    assert registry.interval_for("approval_followups", 1.0) == 900.0
