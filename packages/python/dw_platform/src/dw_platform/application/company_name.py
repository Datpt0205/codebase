"""The company's own name, as its Admin keeps it in the platform's settings.

A context reading other companies' documents asks it, so that the company
itself, named there as the maker or the seller, is never taken for one of its
customers. The name has this one owner; no context types it out."""

from __future__ import annotations

import uuid
from typing import Protocol


class CompanyNamePort(Protocol):
    async def name(self, tenant_id: uuid.UUID) -> str | None:
        """The name of the company ``tenant_id`` is; None where none is held."""
        ...
