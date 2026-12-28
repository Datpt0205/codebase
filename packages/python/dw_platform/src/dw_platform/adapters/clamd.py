"""`MalwareScanPort` over clamd's ``INSTREAM`` command, on TCP.

The protocol, as clamd documents it: send ``zINSTREAM\\0``, then the file in
chunks, each a 4-byte big-endian length and that many bytes, then a zero
length; clamd answers one NUL-terminated line, ``stream: OK``,
``stream: <signature> FOUND``, or ``... ERROR``.

Everything that is not one of the first two is "unavailable", and the caller
fails closed on it: a refused or reset connection, a deadline passed, a reply
too long or cut short, an ``ERROR`` (a stream past clamd's ``StreamMaxLength``
among them), or words this adapter does not know. A scanner that answers
nonsense is a scanner that did not scan.
"""

from __future__ import annotations

import asyncio
import logging
import re
import struct
from contextlib import suppress
from typing import Final, Literal

from dw_platform.application.malware import (
    MalwareScanPort,
    ScanVerdict,
)

_LOG = logging.getLogger(__name__)

_CHUNK: Final = 64 * 1024
# clamd's whole answer is one short line; anything longer is not clamd.
_REPLY_LIMIT: Final = 1024
_FOUND = re.compile(r"stream: (?P<signature>[!-~][ -~]{0,199}) FOUND")


class ClamdScanner:
    """Scans each file with one connection to clamd at ``host:port``."""

    def __init__(self, host: str, port: int, *, timeout_seconds: float = 30.0) -> None:
        self._host = host
        self._port = port
        self._timeout = timeout_seconds

    async def scan(self, data: bytes) -> ScanVerdict:
        try:
            async with asyncio.timeout(self._timeout):
                reply = await self._instream(data)
        except TimeoutError:
            return ScanVerdict.unavailable("timeout")
        except (OSError, asyncio.IncompleteReadError, asyncio.LimitOverrunError) as exc:
            return ScanVerdict.unavailable(type(exc).__name__)
        return verdict(reply)

    async def _instream(self, data: bytes) -> bytes:
        reader, writer = await asyncio.open_connection(self._host, self._port, limit=_REPLY_LIMIT)
        try:
            writer.write(b"zINSTREAM\0")
            for start in range(0, len(data), _CHUNK):
                chunk = data[start : start + _CHUNK]
                writer.write(struct.pack("!I", len(chunk)) + chunk)
                await writer.drain()
            writer.write(struct.pack("!I", 0))
            await writer.drain()
            return await reader.readuntil(b"\0")
        finally:
            writer.close()
            with suppress(OSError):
                await writer.wait_closed()


def verdict(reply: bytes) -> ScanVerdict:
    """What one clamd reply says, read strictly (module docstring)."""
    text = reply.removesuffix(b"\0").decode("ascii", errors="replace")
    if text == "stream: OK":
        return ScanVerdict.clean()
    if (found := _FOUND.fullmatch(text)) is not None:
        return ScanVerdict.infected(found["signature"])
    return ScanVerdict.unavailable("unexpected reply")


class NoScan:
    """Hands every file over unscanned, saying so: each verdict is
    ``not_scanned`` with why, never ``clean``. ``off``: the deployment turned
    the scan off (`DW_MALWARE_SCAN=off`, ADR
    0010-document-intake-at-real-size-and-format decision 6 addendum,
    2026-12-01); ``skip``: a host-run local process, which cannot reach a
    scanner that publishes no port. It says so in the log, once."""

    def __init__(self, reason: Literal["off", "skip"]) -> None:
        self._reason: Literal["off", "skip"] = reason
        self._warned = False

    async def scan(self, data: bytes) -> ScanVerdict:
        if not self._warned:
            _LOG.warning(
                "attachments are NOT scanned for malware (DW_MALWARE_SCAN=%s)",
                self._reason,
            )
            self._warned = True
        return ScanVerdict.not_scanned(self._reason)


def malware_scanner(mode: str, *, host: str, port: int, deployed: bool) -> MalwareScanPort:
    """The scanner a process's settings name: clamd, or none where that is
    allowed. One function for the API and the worker, so the two cannot
    disagree on what ``off`` and ``skip`` may do (`MalwareScanMode`): ``off``
    is a deployment's decision and allowed anywhere; ``skip`` is a
    developer's and refused deployed. Anything else is refused."""
    if mode == "clamd":
        return ClamdScanner(host, port)
    if mode == "off":
        return NoScan("off")
    if mode == "skip" and not deployed:
        return NoScan("skip")
    if mode == "skip":
        raise ValueError(
            "a deployed profile scans every attachment unless the deployment turns the scan"
            " off (DW_MALWARE_SCAN=off): DW_MALWARE_SCAN=skip is refused"
        )
    raise ValueError(f"DW_MALWARE_SCAN is clamd, off or skip, not {mode!r}")
