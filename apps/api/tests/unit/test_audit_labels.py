"""Every action the platform audits has its own words on "Nhật ký kiểm toán": one without them is
drawn as "Hoạt động hệ thống", so a role change
or a locked account read as nothing in particular.

Reads the platform packages' source for quoted codes in the namespaces audit
actions use. It cannot see one built from a variable (`platform.mail_folder.
{owed.value}`, the watch's levels) or a context's own; those are the page's
table to keep.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

REPO = Path(__file__).resolve().parents[4]
SOURCES = [
    *(REPO / "packages/python" / f"dw_{name}/src" for name in ("platform", "agent_runtime")),
    *(REPO / "packages/python" / f"dw_{name}/src" for name in ("knowledge", "memory")),
    *(REPO / "apps" / name / "src" for name in ("api", "worker")),
]
_CODE = re.compile(
    r"\"((?:platform|approval|run|memory|knowledge|support|tenant|sandbox)\.[a-z_]+(?:\.[a-z_]+)*)\""
)
_LABELLED = re.compile(r"^\s*\"([a-z0-9_.]+)\": \{", re.MULTILINE)
# Quoted the same way and never an audit action.
_SCOPE = re.compile(r".*\.(read|write|link|admin|provision|publish_global|grant|request|review)")
_OTHER = {
    # Lists' and keys' names.
    "knowledge.attachments",
    "knowledge.documents",
    "memory.items",
    # An event and two prompts.
    "memory.candidate_proposed",
    "platform.context_summary",
    "platform.context_summary_update",
    # Kinds of notice.
    "platform.approval.nominated",
    "platform.outbox.exhausted",
}


def test_every_platform_action_has_its_own_words_on_the_audit_page() -> None:
    codes = {
        code
        for root in SOURCES
        for path in root.rglob("*.py")
        for code in _CODE.findall(path.read_text(encoding="utf-8"))
        if not _SCOPE.fullmatch(code) or code == "platform.membership.grant"
    }
    page = (REPO / "apps/web/app/audit/page.tsx").read_text(encoding="utf-8")

    assert {"platform.membership.revoke", "support.access", "approval.decided"} <= codes
    assert codes - _OTHER - set(_LABELLED.findall(page)) == set()
