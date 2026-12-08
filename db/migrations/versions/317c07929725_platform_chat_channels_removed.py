"""platform chat channels removed

Revision ID: 317c07929725
Revises: f1576bf82a5a
Create Date: 2026-12-08 03:18:38.523620+00:00

The platform carries no chat channel (owner, 2026-12-08: Zalo goes, and every
other channel with it; Teams is the next one, when it is built). Zalo was the
only channel that ever shipped, so with its code gone what it wrote has no
writer and no reader, and it goes:

- **The link** (ADR 0005): `channel_link_nonces`, the `zalo` rows of
  `external_identities` and the partial unique index that held one chat per
  user (02930a73bbdf).
- **The inbound side** (ADR 0005, ADR 0008): `channel_inbound_messages`,
  `channel_preferences` (9f2becb1bf80) and the webhook queue
  `channel_inbound_updates` (395acbcad324).
- **Deciding in a chat** (ADR 0007): `approval_view_receipts`,
  `approval_decision_codes` and `prune_approval_decision_codes()`
  (e399be8c0a2d).
- **The delivery outbox** (ADR 0006): `channel_deliveries` with
  `channel_delivery_scopes_due()`, `prune_channel_deliveries()` (5a25154e0296)
  and `expire_pending_channel_deliveries()` (983b509c3f0f). No channel queues
  into it, so it is not kept as a seam nobody writes: the next channel declares
  its own delivery. `deliver_notification` goes back to the inbox-only body
  5a25154e0296 replaced, taken from that revision rather than written again;
  it keeps its signature, so `CREATE OR REPLACE` keeps its EXECUTE grant.

Kept: `approval_decisions.channel` and its CHECK (`web`, `zalo`), because a
decision row is a record of where it was made;
`uq_approval_requests_tenant_id_workspace_id_id`, a key on approvals that costs
nothing; the audit trail.

The downgrade recreates every object exactly, by running the upgrade of each
revision that made it, in the order they ran (each is idempotent: it creates
only what is missing, and its grants land the same however often they run).
The deleted rows are not recoverable.
"""

from __future__ import annotations

from types import ModuleType

from alembic import context, op
from alembic.script import ScriptDirectory

revision = "317c07929725"
down_revision = "f1576bf82a5a"
branch_labels = None
depends_on = None

# Each revision that created what this one drops, in the order they ran.
_CREATED_BY = (
    "02930a73bbdf",
    "9f2becb1bf80",
    "5a25154e0296",
    "e399be8c0a2d",
    "395acbcad324",
    "983b509c3f0f",
)
# The revision whose inbox-only `deliver_notification` this one restores.
_DELIVERIES = "5a25154e0296"


def _revision(rev: str) -> ModuleType:
    script = ScriptDirectory.from_config(context.config).get_revision(rev)
    assert script is not None, rev
    return script.module


def upgrade() -> None:
    op.execute(_revision(_DELIVERIES)._DELIVER_INBOX_ONLY)
    op.execute("DROP FUNCTION platform.expire_pending_channel_deliveries(interval, uuid, text)")
    op.execute("DROP FUNCTION platform.prune_channel_deliveries()")
    op.execute("DROP FUNCTION platform.channel_delivery_scopes_due(text)")
    op.execute("DROP TABLE platform.channel_deliveries")

    op.execute("DROP TABLE platform.channel_inbound_updates")
    op.execute("DROP FUNCTION platform.prune_approval_decision_codes()")
    op.execute("DROP TABLE platform.approval_decision_codes")
    op.execute("DROP TABLE platform.approval_view_receipts")
    op.execute("DROP TABLE platform.channel_preferences")
    op.execute("DROP TABLE platform.channel_inbound_messages")
    op.execute("DROP TABLE platform.channel_link_nonces")
    op.execute("DROP INDEX platform.uq_external_identities_user_id_provider")
    op.execute("DELETE FROM platform.external_identities WHERE provider = 'zalo'")


def downgrade() -> None:
    for rev in _CREATED_BY:
        _revision(rev).upgrade()
