"""The API's way out when another company is bound, measured.

`stop_for_restart` must END the process the image runs (uvicorn, the CMD of
`infra/docker/api.Dockerfile`), cleanly, so compose's `restart:
unless-stopped` starts it again on the new binding. A comment saying uvicorn
handles SIGTERM is a claim about a library (failure-modes #4); this runs the
real uvicorn with the real function and watches it exit.
"""

from __future__ import annotations

import signal
import subprocess
import sys
import textwrap
from pathlib import Path
from typing import Any

import pytest
import yaml

pytestmark = pytest.mark.unit

REPO = Path(__file__).resolve().parents[4]


class _ComposeLoader(yaml.SafeLoader):
    """Reads compose's `!reset`-style tags as their plain value."""


def _tagged(loader: yaml.SafeLoader, _suffix: str, node: yaml.Node) -> object:
    if isinstance(node, yaml.SequenceNode):
        return loader.construct_sequence(node)
    if isinstance(node, yaml.MappingNode):
        return loader.construct_mapping(node)
    return loader.construct_scalar(node)  # type: ignore[arg-type]


_ComposeLoader.add_multi_constructor("!", _tagged)


def _services(path: Path) -> dict[str, Any]:
    loaded = yaml.load(path.read_text(encoding="utf-8"), Loader=_ComposeLoader)
    return loaded.get("services") or {}


_APP = textwrap.dedent(
    """
    import asyncio
    from contextlib import asynccontextmanager

    from fastapi import FastAPI

    from dw_api.bootstrap.wiring import stop_for_restart


    @asynccontextmanager
    async def lifespan(app):
        asyncio.get_running_loop().call_later(0.5, stop_for_restart)
        yield
        print("lifespan shut down", flush=True)


    app = FastAPI(lifespan=lifespan)
    """
)


@pytest.mark.skipif(sys.platform == "win32", reason="SIGTERM is TerminateProcess on Windows")
def test_stop_for_restart_ends_uvicorn_cleanly(tmp_path: Path) -> None:
    (tmp_path / "restart_probe.py").write_text(_APP, encoding="utf-8")
    finished = subprocess.run(
        [sys.executable, "-m", "uvicorn", "restart_probe:app", "--port", "0"],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    # uvicorn 0.53 on Linux shuts down cleanly, then raises the SIGTERM it
    # caught again, so the process ends by that signal (-15; measured on CI,
    # 2026-12-02); an older one returned 0. Either is a clean end, and
    # compose's `restart: unless-stopped` starts the container again after
    # both: only `docker stop` keeps it down.
    assert finished.returncode in (0, -signal.SIGTERM), finished.stderr
    assert "lifespan shut down" in finished.stdout
    assert "Finished server process" in finished.stderr


def test_the_api_and_the_worker_are_started_again_when_they_stop() -> None:
    """The other half: a process that exits on a new binding is only right
    where something starts it again. No overlay the on-premises stack adds
    (`infra/onprem/stack.sh`) may take the policy away."""
    compose = REPO / "infra" / "compose"
    base = _services(compose / "docker-compose.yml")
    for service in ("api", "worker"):
        assert base[service]["restart"] == "unless-stopped", service
    for overlay in sorted(compose.glob("docker-compose.*.yml")):
        services = _services(overlay)
        for service in ("api", "worker"):
            assert "restart" not in (services.get(service) or {}), (overlay.name, service)
