"""A global document is published on the check stamped at enqueue, never on `scope`.

The ingest lane has no caller to ask: it used to ingest every job with no
scopes, so the gateway refused every global document, the platform admin's
included. Now the job row carries `publish_global_checked`, set by the queue
only when the uploader held `knowledge.publish_global`, and the lane hands the gateway that scope
for a stamped global
job alone. A row that says `global` without the stamp (written around the
queue, or before the stamp existed) reaches the real gateway without the
scope and is refused there.
"""

from __future__ import annotations

import dataclasses
from dataclasses import dataclass, field
from typing import Any

import pytest
from test_ingest_consumer import INDEXED, _drain, _job, _run

from dw_kernel.ports import SystemClock, Uuid4Generator
from dw_knowledge.gateway import (
    GLOBAL_PUBLISH_SCOPE,
    IngestDocumentCommand,
    IngestedDocument,
    KnowledgeGateway,
)
from dw_platform.application.access_context import AccessContext

pytestmark = pytest.mark.unit


class _Untouched:
    """Any use of a dependency past the gateway's scope check fails the test."""

    def __getattr__(self, name: str) -> Any:
        raise AssertionError(f"the gateway went past its scope check ({name})")


@dataclass
class _RecordingGateway:
    contexts: list[AccessContext] = field(default_factory=list)

    async def ingest_document(
        self, command: IngestDocumentCommand, context: AccessContext
    ) -> IngestedDocument:
        self.contexts.append(context)
        return IngestedDocument(document_id=INDEXED, chunk_count=1, storage_key=command.title)


async def test_a_global_job_without_the_stamp_is_refused_by_the_gateway() -> None:
    forged = dataclasses.replace(_job(), scope="global", publish_global_checked=False)
    store, components = _drain(forged)
    components.gateway = KnowledgeGateway(
        session_factory=_Untouched(),  # type: ignore[arg-type]
        vector_index=_Untouched(),  # type: ignore[arg-type]
        embeddings=_Untouched(),  # type: ignore[arg-type]
        object_storage=_Untouched(),  # type: ignore[arg-type]
        clock=SystemClock(),
        id_generator=Uuid4Generator(),
    )

    await _run(components)

    assert store.done == []
    assert len(store.failed) == 1
    assert store.failed[0].startswith("PermissionDeniedError"), store.failed


async def test_a_stamped_global_job_is_ingested_under_the_scope_it_was_checked_for() -> None:
    stamped = dataclasses.replace(_job(), scope="global", publish_global_checked=True)
    store, components = _drain(stamped)
    gateway = _RecordingGateway()
    components.gateway = gateway  # type: ignore[assignment]

    await _run(components)

    assert len(store.done) == 1
    assert [c.scopes for c in gateway.contexts] == [frozenset({GLOBAL_PUBLISH_SCOPE})]


async def test_a_company_job_never_carries_the_scope() -> None:
    """The stamp means "checked for global"; on a company document it grants
    nothing, so a stray true on a tenant row cannot lend the scope."""
    odd = dataclasses.replace(_job(), scope="tenant", publish_global_checked=True)
    _store, components = _drain(odd)
    gateway = _RecordingGateway()
    components.gateway = gateway  # type: ignore[assignment]

    await _run(components)

    assert [c.scopes for c in gateway.contexts] == [frozenset()]
