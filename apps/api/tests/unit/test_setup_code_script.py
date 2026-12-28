"""`scripts/setup_code.py`: the link IT opens carries the code in its
fragment, which the /setup page fills in (`apps/web/lib/setup-code.ts`,
`setupCodeFromLink`), so nobody retypes it; a fragment is never sent, so the
code reaches no proxy's access log."""

from __future__ import annotations

import importlib.util
from pathlib import Path
from urllib.parse import urlsplit

import pytest

pytestmark = pytest.mark.unit

REPO = Path(__file__).resolve().parents[4]
_SPEC = importlib.util.spec_from_file_location("setup_code", REPO / "scripts" / "setup_code.py")
assert _SPEC is not None and _SPEC.loader is not None
setup_code = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(setup_code)


def test_the_link_is_the_page_with_the_code_in_its_fragment_only() -> None:
    link = setup_code.setup_link(
        setup_code.setup_page_url("https://dw.site.example/"), "EJK5-WMXX-8R7Q"
    )

    parts = urlsplit(link)
    assert (parts.scheme, parts.netloc, parts.path) == ("https", "dw.site.example", "/setup")
    assert parts.query == ""
    assert parts.fragment == "ma=EJK5-WMXX-8R7Q"


def test_without_a_known_host_the_link_names_the_placeholder() -> None:
    assert setup_code.setup_link(setup_code.setup_page_url(None), "C") == (
        "https://<DW_WEB_HOST>/setup#ma=C"
    )
