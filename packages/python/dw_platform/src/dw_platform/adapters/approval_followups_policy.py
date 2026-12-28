"""The `approval_followups` policy's platform layer, read from its file.

The composition root pins the file by name, like `mail_watch`; its name and
its content both state the version, and a name that disagrees is a file
somebody edited without bumping one of the two, refused as it loads.
"""

from __future__ import annotations

from pathlib import Path

import yaml

from dw_platform.application.rule_versions import RuleBook, RuleVersionLookupPort
from dw_platform.domain.approval_followups import POLICY_ID, ApprovalFollowupsPolicy


def load_approval_followups_policy(path: Path) -> ApprovalFollowupsPolicy:
    raw = yaml.safe_load(path.read_bytes())
    if not isinstance(raw, dict) or raw.get("policy_id") != POLICY_ID:
        raise ValueError(f"{path.name} is not a {POLICY_ID} document")
    raw.pop("schema_version", None)
    policy = ApprovalFollowupsPolicy.model_validate(raw)
    if path.name != f"{policy.ref}.yaml":
        raise ValueError(f"{path.name} holds {policy.ref}")
    return policy


def approval_followups_book(path: Path, stored: RuleVersionLookupPort) -> RuleBook:
    """The policy in force per tenant: its own approved version of key
    `approval_followups` from ``stored``, else the file at ``path``."""
    policy = load_approval_followups_policy(path)
    return RuleBook(platform={POLICY_ID: policy}, stored=stored, released={policy.ref: policy})
