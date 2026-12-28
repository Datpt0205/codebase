"""Print the one-time setup code that makes the first Platform Operator.

Run as the migrator, which alone may write the code. On a host,
``scripts/deploy.sh setup-code <environment>`` runs it from the api image on
the stack's own network. On a developer's machine:

    DW_DATABASE_URL=postgresql+asyncpg://dw_migrator:...@host/dw \\
        uv run python scripts/setup_code.py

While no operator exists it replaces any earlier code with a fresh one and
prints it, with a link that carries it (``setup_link``, filled in by the
page) and the page to open: ``DW_PUBLIC_WEB_URL`` + ``/setup`` (the hosted
overlay gives the migrate service ``https://<DW_WEB_HOST>``; without it the
line names the placeholder). There the first administrator makes their account
with the code and signs in; with AD they sign in with their Windows account
and type it on "Thiết lập lần đầu". Either way they become the first
operator. Once an operator exists it says so and writes nothing. The code is
printed here and nowhere else: never logged.
``scripts/grant_platform_operator.py`` stays as IT's last fallback, and
withdraws a code left over.
"""

from __future__ import annotations

import asyncio
import os
import sys

from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from dw_platform.adapters.persistence.first_setup import SqlFirstSetupStore
from dw_platform.application.first_setup import issue_setup_code


async def _run(database_url: str) -> int:
    engine = create_async_engine(database_url, hide_parameters=True)
    try:
        issued = await issue_setup_code(
            SqlFirstSetupStore(async_sessionmaker(engine, expire_on_commit=False))
        )
    finally:
        await engine.dispose()
    if issued.code is None:
        print(
            f"DW đã được thiết lập ({issued.operator_count} quản trị viên nền tảng): "
            "không cần mã thiết lập."
        )
        return 0
    page = setup_page_url(os.environ.get("DW_PUBLIC_WEB_URL"))
    print(f"Mã thiết lập DW: {issued.code}")
    print("Mở link này để tạo tài khoản quản trị viên nền tảng đầu tiên (mã đã điền sẵn):")
    print(f"  {setup_link(page, issued.code)}")
    print(
        f"hoặc mở {page} và nhập mã (có AD: đăng nhập bằng tài khoản Windows "
        "rồi nhập mã ở màn hình “Thiết lập lần đầu”)."
    )
    return 0


def setup_page_url(public_web_url: str | None) -> str:
    """The public first-setup page, or its shape when the host is not known."""
    base = (public_web_url or "").strip().rstrip("/")
    return f"{base}/setup" if base else "https://<DW_WEB_HOST>/setup"


def setup_link(page: str, code: str) -> str:
    """The page with the code in its fragment, which the page fills in: a
    fragment never leaves the browser, so the code reaches no proxy's access
    log, and the page takes it out of the address bar once read."""
    return f"{page}#ma={code}"


def main() -> int:
    database_url = os.environ.get("DW_DATABASE_URL")
    if not database_url:
        print("DW_DATABASE_URL is required (the migrator connection).", file=sys.stderr)
        return 1
    return asyncio.run(_run(database_url))


if __name__ == "__main__":
    raise SystemExit(main())
