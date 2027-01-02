"""What a branch adds to the sloppy structure deslop-please finds.

    uv run python scripts/check_slop.py [--base origin/main]

Runs the pinned deslop-please on the merge base and on the working tree, and
prints only what is new: a finding the base did not have, or one that now
stands in more places. Its own ``--allow`` baseline cannot say the second: a
known repeated expression stays allowed when someone writes it out once more,
which is the defect rule 00 is about.

Exit 0: nothing added. 1: something added. 2: it did not run, which is never
a pass. File length and directory width stay with check_structure.py.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import platform
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[1]
VERSION = "0.4.0"
RELEASES = "https://github.com/deterministic-machines/deslop-please/releases/download"
LINUX_X86 = "x86_64-unknown-linux-musl"
# The sha256 of each release archive, as GitHub reports it for v0.4.0.
ARCHIVES = {
    LINUX_X86: "89250709dfd28a27880444924f1aa71d8a012d3752d4e4ca0925aae354826d59",
    "aarch64-unknown-linux-musl": (
        "a5d1ce617c3a3727afa9f7f138836a90f2d8e20ded731ff35d4b9866ba500607"
    ),
    "aarch64-apple-darwin": "03dec97a4d85bb1152f8ff23e861b83aa908f331ddbc8c056bd8e362dea61a24",
}
NATIVE = {
    ("Linux", "x86_64"): LINUX_X86,
    ("Linux", "aarch64"): "aarch64-unknown-linux-musl",
    ("Darwin", "arm64"): "aarch64-apple-darwin",
}
IMAGE = "alpine:3.20.10"
IGNORED = "wide-directory,long-file"
# How many places a finding names, in the words of each lint that counts them.
_PLACES = re.compile(
    r"written out in (\d+) places|and (\d+) functions? more are all|: (\d+) places? in \d+ module"
)

Finding = dict[str, Any]


class NotRunError(Exception):
    """The check could not run; the message says what is missing."""


def places(finding: Finding) -> int:
    match = _PLACES.search(finding["message"])
    return int(next(group for group in match.groups() if group)) if match else 1


def added(base: list[Finding], head: list[Finding]) -> list[Finding]:
    """The findings of ``head`` that ``base`` lacks or has in fewer places.

    Several findings can share one key (the same expression in groups the tool
    keeps apart), so a key's findings are paired largest first, never by key alone.
    """
    before: dict[tuple[str, str], list[int]] = {}
    for finding in sorted(base, key=places):
        before.setdefault((finding["lint"], finding["key"]), []).append(places(finding))
    new = []
    for finding in sorted(head, key=places, reverse=True):
        known = before.get((finding["lint"], finding["key"]))
        if places(finding) > (known.pop() if known else 0):
            new.append(finding)
    return new


def binary(target: str) -> Path:
    """The pinned binary for ``target``, downloaded once and checked."""
    home = Path.home() / ".cache" / "dw-tools" / f"deslop-please-{VERSION}-{target}"
    path = home / "deslop-please"
    if path.exists():
        return path
    url = f"{RELEASES}/v{VERSION}/deslop-please-{target}-v{VERSION}.tar.gz"
    try:
        with urllib.request.urlopen(url, timeout=60) as answer:
            archive = answer.read()
    except OSError as error:
        raise NotRunError(f"cannot download {url}: {error}") from error
    if hashlib.sha256(archive).hexdigest() != ARCHIVES[target]:
        raise NotRunError(f"{url} is not the archive pinned in {Path(__file__).name}")
    home.mkdir(parents=True, exist_ok=True)
    with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
        tar.extract("deslop-please", home, filter="data")
    path.chmod(0o755)
    return path


def command(tree: Path) -> list[str]:
    """Native where a binary is released, else the Linux one in a container."""
    flags = ["--json", "--ignore", IGNORED]
    native = NATIVE.get((platform.system(), platform.machine()))
    if native:
        return [str(binary(native)), *flags]
    if not shutil.which("docker"):
        raise NotRunError(
            "deslop-please has no binary for this machine and Docker is not here: "
            "run it on a Linux machine (.claude/skills/deslop/SKILL.md)"
        )
    mounts = ["-v", f"{binary(LINUX_X86).parent}:/tool:ro", "-v", f"{tree}:/tree:ro"]
    run = ["docker", "run", "--rm", "--network", "none", *mounts, "-w", "/tree", IMAGE]
    return [*run, "/tool/deslop-please", *flags]


def findings(tree: Path) -> list[Finding]:
    done = subprocess.run(command(tree), cwd=tree, capture_output=True, encoding="utf-8")
    try:
        found: list[Finding] = json.loads(done.stdout)["diagnostics"]
    except (ValueError, KeyError) as error:
        raise NotRunError(f"deslop-please failed: {done.stderr.strip()[:500]}") from error
    return found


def git(*args: str) -> bytes:
    done = subprocess.run(["git", "-C", str(REPO), *args], capture_output=True)
    if done.returncode:
        raise NotRunError(done.stderr.decode(errors="replace").strip())
    return done.stdout


def export_base(commit: str, into: Path) -> None:
    with tarfile.open(fileobj=io.BytesIO(git("archive", commit, "--", ".", ":!vendor"))) as tar:
        tar.extractall(into, filter="data")


def export_working_tree(into: Path) -> None:
    listed = git("ls-files", "-z", "-co", "--exclude-standard", "--", ".", ":!vendor")
    for name in filter(None, listed.decode().split("\0")):
        source = REPO / name
        if source.is_file():
            (into / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, into / name)


def main() -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--base", default="origin/main")
    base_ref = parser.parse_args().base
    try:
        with tempfile.TemporaryDirectory() as scratch:
            before, after = Path(scratch, "before"), Path(scratch, "after")
            before.mkdir()
            after.mkdir()
            export_base(git("merge-base", base_ref, "HEAD").decode().strip(), before)
            export_working_tree(after)
            command(after)  # fetch the binary once, before two threads want it
            with ThreadPoolExecutor() as pool:
                base, head = pool.map(findings, (before, after))
    except NotRunError as error:
        print(f"check_slop: NOT RUN: {error}", file=sys.stderr)
        return 2
    new = added(base, head)
    for finding in new:
        where = f"{finding['file']}:{finding['line']}" if finding["file"] else finding["key"]
        print(f"{where}: {finding['lint']}: {finding['message']}")
        for note in finding["notes"]:
            print(f"    {note}")
    print(f"check_slop: {len(new)} added against {base_ref} ({len(base)} there already)")
    return 1 if new else 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    raise SystemExit(main())
