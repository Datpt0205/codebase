"""A memory superseded through the API loses its Qdrant point (reachability 2026-12-01).

The worker's `MemoryService` was built with `vector_purge`; the API's was not,
so a supersession the API made left the replaced memory's point in the
collection, still rankable. Both halves now come from one ranker instance, so
the collection recall orders is the collection supersession deletes from.
"""

from __future__ import annotations

import pytest
from test_reachability_wiring import _container

from dw_memory.adapters.qdrant_ranker import QdrantMemoryRanker

pytestmark = pytest.mark.unit


def test_the_api_memory_service_purges_superseded_vectors_where_deployed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    memory = _container(monkeypatch).memory_service

    assert isinstance(memory.vector_purge, QdrantMemoryRanker)
    assert memory.vector_purge is memory.ranker
