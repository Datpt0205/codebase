"""One "Việc của tôi" across every DW.

No scope beyond membership, like `/me`: each source checks its own read
scope and answers nothing to a caller who holds none in it, and the database
narrows every read to the caller's tenant and workspace. A source that fails
is named in `unanswered`; the rest still show. Nothing is decided here: an
item links to its own page, which carries the decision's buttons.
"""

from __future__ import annotations

from datetime import date, datetime

from fastapi import APIRouter
from pydantic import BaseModel

from dw_api.dependencies.auth import RequireAccessContext
from dw_api.dependencies.services import RequireContainer
from dw_kernel.errors import InfrastructureError

router = APIRouter(prefix="/my-work", tags=["my-work"])


class MyWorkItemView(BaseModel):
    # The source's key: `approvals`, or the context's (`sales`).
    source: str
    # The source's codes, worded by its own label table on the page.
    kind: str
    id: str
    action: str
    # The record's identifier (a PO number, a request number); never an amount.
    subject: str | None
    due: date | None
    late: bool
    since: datetime
    # A path in the web app to the item in its own page.
    link: str


class MyWorkView(BaseModel):
    items: list[MyWorkItemView]
    # Sources that did not answer, by key: the page names them.
    unanswered: list[str]
    # Sources holding more than they gave: their own page lists every item.
    more: list[str]


@router.get("", response_model=MyWorkView)
async def my_work(context: RequireAccessContext, container: RequireContainer) -> MyWorkView:
    if container.my_work is None:
        raise InfrastructureError("database is not configured")
    found = await container.my_work.items(context)
    return MyWorkView(
        items=[
            MyWorkItemView(
                source=entry.source,
                kind=entry.item.kind,
                id=entry.item.id,
                action=entry.item.action,
                subject=entry.item.subject,
                due=entry.item.due,
                late=entry.item.late,
                since=entry.item.since,
                link=entry.item.link,
            )
            for entry in found.items
        ],
        unanswered=list(found.unanswered),
        more=list(found.more),
    )
