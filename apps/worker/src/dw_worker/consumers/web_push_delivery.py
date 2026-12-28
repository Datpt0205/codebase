"""Web push delivery: in-app notifications out to the devices a person turned
push on from (ADR 0006-provider-neutral-channel-delivery-outbox).

``platform.deliver_notification`` queues a ``web_push`` row in
``platform.channel_deliveries`` for every recipient holding a push
subscription in the workspace, in the transaction
that addresses the notification. This lane sends them. Per tick it asks which
tenant/workspace scopes have due rows, then claims them one at a time, each in
its own transaction bound to that scope, the row locked (``FOR UPDATE SKIP
LOCKED``) while it is sent:

1. the recipient must still belong to the workspace, or the row is
   ``cancelled`` (``recipient_not_member``);
2. the person's choices, as they stand now (`NotificationPreferences.decide`): a kind they turned
off is
   ``cancelled`` (``push_turned_off``), the inbox still holding the notice;
   inside their quiet hours the row waits, unattempted, until they end
   (``defer_until``), and the claim's ``next_attempt_at <= now()`` keeps it
   until then;
3. the push goes to each of their devices in that workspace
   (`WebPushService.push`): a device whose service says gone is removed there;
4. no device took it (none left, or every one failed): ``failed``
   (``no_device_reached``), the inbox still holds the item;
5. the push service itself raised: one attempt more after a delay that
   doubles, ``failed`` (``attempts_exhausted``) at ``MAX_ATTEMPTS``;
6. one device or more took it: ``sent``.

What leaves is the notification's title, the place it happened and its link,
under one tag, so several pushes replace each other on the lock screen rather
than pile up (`apps/web/public/sw.js`); never its body.
"""

from __future__ import annotations

import logging
import uuid
from collections.abc import Awaitable, Callable, Mapping, Sequence
from contextlib import AbstractAsyncContextManager
from datetime import datetime, timedelta
from typing import Final, Protocol

from dw_observability.metrics import DW_CHANNEL_DELIVERY_EXHAUSTED_TOTAL
from dw_observability.telemetry import TelemetryPort
from dw_platform.domain.notification_preferences import PushDecision
from dw_worker.consumers.scope_failures import raise_if_failed

logger = logging.getLogger("dw_worker.web_push_delivery")

# Five attempts, then failed. The delays between them double from BASE_DELAY:
# 1, 2, 4 and 8 minutes, so a push service outage of a quarter of an hour is
# ridden out.
MAX_ATTEMPTS = 5
# The reason a row gets at the ceiling; the one end that is the system's, not
# the recipient's, and so the one `DwDeliveryExhausted` counts.
EXHAUSTED = "attempts_exhausted"
BASE_DELAY = timedelta(minutes=1)
# Rows claimed per scope per tick, so one busy workspace cannot starve the
# others of a tick; the rest wait for the next.
BATCH_PER_SCOPE = 20

CHANNEL: Final = "web_push"
# One tag for every inbox push: the newest replaces the one before it.
TAG: Final = "dw-inbox"


# Why a row the person turned off is not pushed.
TURNED_OFF: Final = "push_turned_off"


def backoff(attempts_made: int) -> timedelta:
    """The wait before the next attempt, after ``attempts_made`` failed ones."""
    return BASE_DELAY * int(2 ** (attempts_made - 1))


class DeliveryScopeRef(Protocol):
    @property
    def tenant_id(self) -> uuid.UUID: ...

    @property
    def workspace_id(self) -> uuid.UUID: ...


class PushClaim(Protocol):
    """One due row, locked in an open transaction until settled, with what a
    push also reads: the notice's key (its kind) and the wait for the end of
    quiet hours."""

    @property
    def recipient_user_id(self) -> uuid.UUID: ...

    @property
    def title(self) -> str: ...

    @property
    def link(self) -> str | None: ...

    @property
    def attempts(self) -> int: ...

    @property
    def tenant_name(self) -> str: ...

    @property
    def workspace_name(self) -> str: ...

    @property
    def source_key(self) -> str: ...

    async def recipient_may_receive(self) -> bool: ...

    async def mark_sent(self, external_message_id: str, chat_reference: str) -> None: ...

    async def mark_failed(self, reason: str, error: str) -> None: ...

    async def mark_cancelled(self, reason: str) -> None: ...

    async def retry_later(self, error: str, delay: timedelta) -> None: ...

    async def defer_until(self, at: datetime) -> None: ...


class PushOutboxPort(Protocol):
    """``dw_platform.adapters.persistence.channel_deliveries.SqlChannelOutbox``."""

    async def due_scopes(self, channel: str) -> Sequence[DeliveryScopeRef]: ...

    def claim_next(
        self, channel: str, scope: DeliveryScopeRef
    ) -> AbstractAsyncContextManager[PushClaim | None]: ...


class PushChoicesPort(Protocol):
    """`dw_platform.application.notification_preferences.NotificationPreferences.decide`."""

    async def decide(
        self,
        tenant_id: uuid.UUID,
        workspace_id: uuid.UUID,
        person: uuid.UUID,
        source_key: str,
    ) -> PushDecision: ...


class PushResultRef(Protocol):
    @property
    def reached(self) -> int: ...


class PushPort(Protocol):
    """`dw_platform.application.web_push.WebPushService.push`."""

    async def push(
        self,
        tenant_id: uuid.UUID,
        workspace_id: uuid.UUID,
        person: uuid.UUID,
        payload: Mapping[str, object],
    ) -> PushResultRef: ...


def payload(claim: PushClaim) -> dict[str, object]:
    """The five fields the service worker reads (`sw.js`), nothing else."""
    return {
        "title": claim.title,
        "body": f"{claim.tenant_name} · {claim.workspace_name}",
        "url": claim.link or "/",
        "count": 1,
        "tag": TAG,
    }


async def _deliver(
    claim: PushClaim, scope: DeliveryScopeRef, push: PushPort, choices: PushChoicesPort
) -> str | None:
    """Settles the row; answers the reason when it ended ``failed``."""
    if not await claim.recipient_may_receive():
        await claim.mark_cancelled("recipient_not_member")
        return None
    decision = await choices.decide(
        scope.tenant_id, scope.workspace_id, claim.recipient_user_id, claim.source_key
    )
    if decision.action == "skip":
        await claim.mark_cancelled(TURNED_OFF)
        return None
    if decision.action == "later":
        assert decision.at is not None
        await claim.defer_until(decision.at)
        return None
    try:
        result = await push.push(
            scope.tenant_id, scope.workspace_id, claim.recipient_user_id, payload(claim)
        )
    except Exception as exc:
        made = claim.attempts + 1
        error = type(exc).__name__  # an endpoint is a capability URL: never logged
        if made >= MAX_ATTEMPTS:
            await claim.mark_failed(EXHAUSTED, error)
            return EXHAUSTED
        await claim.retry_later(error, backoff(made))
        return None
    if result.reached == 0:
        await claim.mark_failed("no_device_reached", "no device took the push")
        return "no_device_reached"
    await claim.mark_sent(CHANNEL, CHANNEL)
    return None


def build_web_push_delivery_consumer(
    outbox: PushOutboxPort,
    push: PushPort,
    choices: PushChoicesPort,
    *,
    telemetry: TelemetryPort,
    batch_per_scope: int = BATCH_PER_SCOPE,
) -> Callable[[], Awaitable[None]]:
    exhausted = {"channel": CHANNEL}
    telemetry.add_metric(DW_CHANNEL_DELIVERY_EXHAUSTED_TOTAL, 0, exhausted)

    async def consume() -> None:
        failed = 0
        for scope in await outbox.due_scopes(CHANNEL):
            try:
                for _ in range(batch_per_scope):
                    async with outbox.claim_next(CHANNEL, scope) as claim:
                        if claim is None:
                            break
                        reason = await _deliver(claim, scope, push, choices)
                    # After the block: only a settlement that committed counts.
                    if reason == EXHAUSTED:
                        telemetry.add_metric(DW_CHANNEL_DELIVERY_EXHAUSTED_TOTAL, 1, exhausted)
            except Exception:
                logger.exception("web push delivery: a scope failed; the next tick retries")
                failed += 1
        raise_if_failed("web_push_delivery", failed)

    return consume
