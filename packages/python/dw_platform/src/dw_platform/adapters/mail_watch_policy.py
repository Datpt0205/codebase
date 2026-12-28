"""The `mail_watch` policy's platform layer, read from its file.

The composition root pins the file by name, like the retention policy; its
name and its content both state the version, and a name that disagrees is a
file somebody edited without bumping one of the two, refused as it loads.
"""

from __future__ import annotations

from pathlib import Path

import yaml

from dw_platform.application.rule_versions import RuleBook, RuleVersionLookupPort
from dw_platform.domain.mail_watch import POLICY_ID, MailWatchPolicy


def load_mail_watch_policy(path: Path) -> MailWatchPolicy:
    raw = yaml.safe_load(path.read_bytes())
    if not isinstance(raw, dict) or raw.get("policy_id") != POLICY_ID:
        raise ValueError(f"{path.name} is not a {POLICY_ID} document")
    raw.pop("schema_version", None)
    policy = MailWatchPolicy.model_validate(raw)
    if path.name != f"{policy.ref}.yaml":
        raise ValueError(f"{path.name} holds {policy.ref}")
    return policy


def mail_watch_book(path: Path, stored: RuleVersionLookupPort) -> RuleBook:
    """The policy in force per tenant: its own approved version of key
    `mail_watch` from ``stored``, else the file at ``path``."""
    policy = load_mail_watch_policy(path)
    return RuleBook(platform={POLICY_ID: policy}, stored=stored, released={policy.ref: policy})
