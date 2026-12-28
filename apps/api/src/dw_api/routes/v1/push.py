"""The caller's own Web Push devices, and their choices of
which kinds push and when not to.

No scope beyond membership, like `/notifications`: a person turns pushes on
or off for themselves, in the workspace they are signed into. What they may
be told is decided by whoever pushes; this only says where to, and which of
it may ring. The inbox keeps every notice whatever is chosen.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Path, Response

from dw_api.dependencies.auth import RequireAccessContext
from dw_api.dependencies.services import RequireContainer
from dw_kernel.errors import InfrastructureError
from dw_platform.application.notification_preferences import (
    NotificationPreferences,
    PushChoiceIn,
    PushPreferencesView,
)
from dw_platform.application.web_push import (
    EndpointIn,
    PushKeyView,
    SubscriptionIn,
    WebPushService,
)
from dw_platform.domain.notification_preferences import KIND_MAX, QuietHours

router = APIRouter(prefix="/push", tags=["push"])


def _service(container: RequireContainer) -> WebPushService:
    if container.web_push is None:
        raise InfrastructureError("database is not configured")
    return container.web_push


def _choices(container: RequireContainer) -> NotificationPreferences:
    if container.notification_preferences is None:
        raise InfrastructureError("database is not configured")
    return container.notification_preferences


@router.get("/key", response_model=PushKeyView)
async def push_key(context: RequireAccessContext, container: RequireContainer) -> PushKeyView:
    return _service(container).key()


@router.put("/subscription", status_code=204)
async def subscribe(
    body: SubscriptionIn, context: RequireAccessContext, container: RequireContainer
) -> Response:
    # Saving the same subscription again renews it: idempotent by nature.
    await _service(container).subscribe(context, body)
    return Response(status_code=204)


@router.post("/subscription/delete", status_code=204)
async def unsubscribe(
    body: EndpointIn, context: RequireAccessContext, container: RequireContainer
) -> Response:
    await _service(container).unsubscribe(context, body.endpoint)
    return Response(status_code=204)


@router.get("/preferences", response_model=PushPreferencesView)
async def preferences(
    context: RequireAccessContext, container: RequireContainer
) -> PushPreferencesView:
    """The kinds that reached the caller here and their choice for each, and
    their quiet hours."""
    return await _choices(container).view(context)


@router.put("/preferences/kinds/{kind}", status_code=204)
async def set_kind(
    kind: Annotated[str, Path(min_length=1, max_length=KIND_MAX)],
    body: PushChoiceIn,
    context: RequireAccessContext,
    container: RequireContainer,
) -> Response:
    # 404 for a kind no context declares; 409 to turn off a required one.
    await _choices(container).set_push(context, kind, body.push)
    return Response(status_code=204)


@router.put("/quiet-hours", status_code=204)
async def set_quiet_hours(
    body: QuietHours, context: RequireAccessContext, container: RequireContainer
) -> Response:
    await _choices(container).set_quiet(context, body)
    return Response(status_code=204)


@router.delete("/quiet-hours", status_code=204)
async def remove_quiet_hours(
    context: RequireAccessContext, container: RequireContainer
) -> Response:
    await _choices(container).set_quiet(context, None)
    return Response(status_code=204)
