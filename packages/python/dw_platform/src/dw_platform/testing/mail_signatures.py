"""`MailSignaturePort` in memory, for a context's tests and evals.

Each person's signature by tenant, workspace and person, as
`SqlMailSignatures` narrows it: asked under another scope, it finds none. A
test changes ``held`` to play a person editing theirs between two steps.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field


@dataclass
class MemoryMailSignatures:
    held: dict[tuple[uuid.UUID, uuid.UUID, uuid.UUID], str] = field(default_factory=dict)

    async def signature(
        self, tenant_id: uuid.UUID, workspace_id: uuid.UUID, user_id: uuid.UUID
    ) -> str | None:
        return self.held.get((tenant_id, workspace_id, user_id))
