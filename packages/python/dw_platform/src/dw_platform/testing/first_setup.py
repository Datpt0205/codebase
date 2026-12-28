"""The setup code's store in memory, for the platform's and the API's tests.

Keeps the Protocol's promise: a claim works on a copy that becomes the
committed state only when its block ends cleanly, so a refusal rolls the taken
code back, as ``SqlFirstSetupStore``'s transaction does.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import datetime
from uuid import UUID


@dataclass
class SetupState:
    code_hash: str | None = None
    # Operator user id -> note.
    operators: dict[UUID, str] = field(default_factory=dict)
    audits: list[dict[str, object]] = field(default_factory=list)

    def copy(self) -> SetupState:
        return SetupState(self.code_hash, dict(self.operators), list(self.audits))


@dataclass
class _MemoryClaim:
    state: SetupState

    async def take_code_hash(self) -> str | None:
        taken, self.state.code_hash = self.state.code_hash, None
        return taken

    async def operator_count(self) -> int:
        return len(self.state.operators)

    async def make_first_operator(
        self, *, user_id: UUID, note: str, audit_id: UUID, action: str, occurred_at: datetime
    ) -> None:
        if user_id in self.state.operators:
            raise AssertionError("primary key: an operator is added once")
        self.state.operators[user_id] = note
        self.state.audits.append(
            {"id": audit_id, "actor_id": user_id, "action": action, "occurred_at": occurred_at}
        )


@dataclass
class MemoryFirstSetupStore:
    """``FirstSetupStorePort``, ``FirstAccountStorePort`` and
    ``SetupCodeIssuerPort`` in memory."""

    committed: SetupState = field(default_factory=SetupState)

    async def code_hash(self) -> str | None:
        return self.committed.code_hash

    async def record_first_account(
        self,
        *,
        audit_id: UUID,
        actor_id: UUID,
        email: str,
        action: str,
        details: dict[str, object],
        occurred_at: datetime,
    ) -> None:
        self.committed.audits.append(
            {
                "id": audit_id,
                "actor_id": actor_id,
                "action": action,
                "target_id": email,
                "details": details,
                "occurred_at": occurred_at,
            }
        )

    async def operator_count(self) -> int:
        return len(self.committed.operators)

    async def has_code(self) -> bool:
        return self.committed.code_hash is not None

    async def replace_code(self, code_hash: str) -> None:
        self.committed.code_hash = code_hash

    @asynccontextmanager
    async def claiming(self) -> AsyncIterator[_MemoryClaim]:
        work = self.committed.copy()
        yield _MemoryClaim(work)  # an exception skips the commit below
        self.committed = work
