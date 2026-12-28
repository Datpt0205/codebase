"""A context's files in the object store, their rows keeping the key (`CLAUDE.md`,
"Data model rules").

Domain-neutral, so every context keeps its files the one way: the bytes in
the artifacts bucket, the row naming them by key, never by URL.

- **The key** (`file_key`) leads with the tenant and the workspace, names
  the context and the kind (`FileKind`: `sales/chat-files`,
  `purchasing/mail-files`, ...) and ends with the bytes' sha256, so the same
  file twice in one workspace is one object, and tenant offboarding, which
  exports and purges a tenant's prefix, takes it along. The hash is computed
  here from the bytes, never taken from a description.
- **Every read is held to the caller's scope** (`owned`) before the store is
  asked, and the bytes read are held to the hash the key names
  (`fetch_file`): a row cannot hand out another workspace's object, and an
  object that changed in the store is an outage, not a file.
- **The object first, then the row** (`store_file`): every store PUTs, an
  identical object included, which renews its modification time.
- **The lane** (`FileObjectLane`, one per context in the worker) does the
  rest per workspace: it copies a row still holding its bytes into the
  store, reads the copy back and holds it to its hash before the row keeps
  the key (the bytes stay until a later migration drops them), and deletes
  an object of its kinds that no row names once it is older than
  `ORPHAN_GRACE`. The grace is what keeps the dedupe safe: an upload re-PUTs
  the object it shares before its row commits. Deleting a row is how a file
  is deleted: its object, named by no row, goes with the next sweep.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Final, Protocol

from dw_kernel.errors import InfrastructureError, NotFoundError
from dw_kernel.ids import TenantId, WorkspaceId
from dw_kernel.ports import IdGenerator, UtcClock
from dw_platform.domain.audit import AuditEvent, lane_audit_event

# How old an object no row names must be before a lane deletes it.
ORPHAN_GRACE: Final = timedelta(days=1)
# Never served from the store: the API hands a file out under its own name.
_CONTENT_TYPE: Final = "application/octet-stream"
_SHA256: Final = re.compile(r"[0-9a-f]{64}")
_SEGMENT: Final = re.compile(r"[a-z][a-z0-9-]*")
# How many keys one question to the rows names.
_KEYS_PER_ASK: Final = 500


class FileScope(Protocol):
    """Whose file: a verified tenant and workspace (a context's own scope,
    built from the access context or the run, never from a request)."""

    @property
    def tenant_id(self) -> TenantId: ...

    @property
    def workspace_id(self) -> WorkspaceId: ...


@dataclass(frozen=True, slots=True)
class FileKind:
    """One kind of stored file: the context it belongs to (``area``), its
    name, both a path segment of its key, and the resource its audit names."""

    area: str
    name: str
    resource: str

    def __post_init__(self) -> None:
        if not (_SEGMENT.fullmatch(self.area) and _SEGMENT.fullmatch(self.name)):
            raise ValueError(f"a file kind is two path segments, got {self.area}/{self.name}")


class ObjectBytesPort(Protocol):
    """The artifacts bucket, by key."""

    async def put_object(self, key: str, data: bytes, content_type: str) -> str: ...

    async def get_object(self, key: str) -> bytes: ...

    async def delete_object(self, key: str) -> None: ...


class StoredObjectsPort(ObjectBytesPort, Protocol):
    """The artifacts bucket as a lane uses it: the keys under a prefix last
    written before a time."""

    async def keys_before(self, prefix: str, before: datetime) -> list[str]: ...


def kind_prefix(scope: FileScope, kind: FileKind) -> str:
    return f"{scope.tenant_id}/{scope.workspace_id}/{kind.area}/{kind.name}/"


def file_key(scope: FileScope, kind: FileKind, data: bytes) -> str:
    return kind_prefix(scope, kind) + hashlib.sha256(data).hexdigest()


def owned(scope: FileScope, kind: FileKind, key: str) -> str:
    """``key`` when it is one of ``scope``'s keys of ``kind``; a key of
    another workspace, another tenant or another kind is not found."""
    prefix = kind_prefix(scope, kind)
    if not (key.startswith(prefix) and _SHA256.fullmatch(key[len(prefix) :])):
        raise NotFoundError("no such file", details={"kind": kind.name})
    return key


async def store_file(
    objects: ObjectBytesPort, scope: FileScope, kind: FileKind, data: bytes
) -> str:
    """Puts ``data`` in the store under its key and returns the key: the
    object first, its row after (module docstring)."""
    key = file_key(scope, kind, data)
    await objects.put_object(key, data, _CONTENT_TYPE)
    return key


async def fetch_file(
    objects: ObjectBytesPort, scope: FileScope, kind: FileKind, key: str
) -> bytes | None:
    """The bytes under ``key``, held to the caller's scope first and to the
    hash the key names after; None when the store holds no such object.
    Raises `InfrastructureError` when the object is not the one written."""
    mine = owned(scope, kind, key)
    try:
        data = await objects.get_object(mine)
    except NotFoundError:
        return None
    if hashlib.sha256(data).hexdigest() != key.rpartition("/")[2]:
        raise InfrastructureError(
            "the stored file is not the one written", details={"kind": kind.name}
        )
    return data


async def kept_file(
    objects: ObjectBytesPort,
    scope: FileScope,
    kind: FileKind,
    content: bytes | None,
    key: str | None,
) -> bytes | None:
    """A row's bytes: from the store by its key (`fetch_file`), else as a
    row from before the store still keeps them (``content``)."""
    if key is not None:
        return await fetch_file(objects, scope, kind, key)
    return None if content is None else bytes(content)


class FileNamesPort[S: FileScope](Protocol):
    """Which keys the rows of one kind name, in one workspace (RLS)."""

    async def held(self, scope: S, keys: Collection[str]) -> frozenset[str]: ...


class FileRowsPort[S: FileScope](FileNamesPort[S], Protocol):
    """One kind's rows, as the lane copies and sweeps them."""

    async def unkeyed(self, scope: S, limit: int) -> Sequence[tuple[str, ...]]:
        """Up to ``limit`` rows keeping bytes and no key, each by what
        identifies it to its table: never their bytes, read one at a time
        (`kept`), since a mail's attachment may hold 20 MB."""
        ...

    async def kept(self, scope: S, ref: tuple[str, ...]) -> bytes | None:
        """The bytes the row ``ref`` names still keeps; None for none."""
        ...

    async def keep_key(self, scope: S, ref: tuple[str, ...], key: str, event: AuditEvent) -> bool:
        """Writes ``key`` on the row ``ref`` names, and ``event``, in one
        transaction; False, and nothing written, when it has a key already."""
        ...

    async def record(self, scope: S, event: AuditEvent) -> None:
        """Writes ``event``: what the lane did to this kind's objects."""
        ...


@dataclass(frozen=True, slots=True)
class Tended:
    """What one workspace's pass did: rows copied, objects deleted."""

    copied: int = 0
    swept: int = 0


@dataclass(frozen=True)
class FileObjectLane[S: FileScope]:
    """A context's file lane (module docstring), per workspace, audited as
    ``lane``; ``rows`` is one table per kind, the lane's dispatch."""

    lane: str
    rows: Mapping[FileKind, FileRowsPort[S]]
    objects: StoredObjectsPort
    clock: UtcClock
    ids: IdGenerator
    batch: int = 100

    async def tick(self, scope: S) -> Tended:
        copied = swept = 0
        for kind, rows in self.rows.items():
            copied += await self._copy(scope, kind, rows)
            swept += await self._sweep(scope, kind, rows)
        return Tended(copied, swept)

    async def _copy(self, scope: S, kind: FileKind, rows: FileRowsPort[S]) -> int:
        copied = 0
        for ref in await rows.unkeyed(scope, self.batch):
            data = await rows.kept(scope, ref)
            if data is None:
                continue
            key = await store_file(self.objects, scope, kind, data)
            # Read back and held to its hash before the row names it.
            if await fetch_file(self.objects, scope, kind, key) is None:
                raise InfrastructureError(
                    "the copy is not in the store", details={"kind": kind.name}
                )
            event = self._event(
                scope,
                f"{kind.area}.file_object.copied",
                kind.resource,
                "/".join(ref),
                {"kind": kind.name, "sha256": key.rpartition("/")[2], "size_bytes": len(data)},
            )
            copied += await rows.keep_key(scope, ref, key, event)
        return copied

    async def _sweep(self, scope: S, kind: FileKind, rows: FileRowsPort[S]) -> int:
        prefix = kind_prefix(scope, kind)
        stale = [
            key
            for key in await self.objects.keys_before(prefix, self.clock.now() - ORPHAN_GRACE)
            # Only what this lane writes: a key of the kind's shape.
            if key.startswith(prefix) and _SHA256.fullmatch(key[len(prefix) :])
        ]
        swept = 0
        for start in range(0, len(stale), _KEYS_PER_ASK):
            asked = stale[start : start + _KEYS_PER_ASK]
            held = await rows.held(scope, asked)
            deleted = 0
            try:
                for key in (key for key in asked if key not in held):
                    await self.objects.delete_object(owned(scope, kind, key))
                    deleted += 1
            finally:
                # Recorded even when a delete fails: what went is audited.
                if deleted:
                    await rows.record(
                        scope,
                        self._event(
                            scope,
                            f"{kind.area}.file_objects.swept",
                            f"{kind.area}_file_objects",
                            kind.name,
                            {"kind": kind.name, "deleted": deleted},
                        ),
                    )
                swept += deleted
        return swept

    def _event(
        self,
        scope: S,
        action: str,
        resource_type: str,
        resource_id: str,
        details: dict[str, object],
    ) -> AuditEvent:
        return lane_audit_event(
            lane=self.lane,
            event_id=self.ids.new_uuid(),
            tenant_id=TenantId(scope.tenant_id.value),
            workspace_id=WorkspaceId(scope.workspace_id.value),
            action=action,
            resource_type=resource_type,
            resource_id=resource_id,
            occurred_at=self.clock.now(),
            details=details,
        )
