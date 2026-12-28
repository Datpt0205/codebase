"""What a log line is about: the request, the worker lane, the case and its step.

A person sees "Mã yêu cầu: ..." on a failure and sends it to the administrator,
who looks it up in the log; a case's fault is looked up by the case's own code.
Each line carries both ::

    2026-12-24 18:20:01,123 dw_api... ERROR unhandled ... [request=6f1c... case=ABC-... step=...]

`log_scope` opens a scope: one request in the API, one tick of a lane in the
worker. `note` adds to the open scope. The scope is one dict shared by
everything the scope runs, so what a route notes is still there for the
middleware that logs its failure outside it. For the same reason a scope that
handles several cases at once names the last one read: read `case` of a lane's
line as "the case the lane was at", not as proof.

Only ids and codes belong here, never a mail's words or a customer's data.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar

_SCOPE: ContextVar[dict[str, str] | None] = ContextVar("dw_log_scope", default=None)
# A value may come from a header: nothing that could start a line, close the
# bracket or pass for another field.
_UNSAFE = re.compile(r"[^\w.:/-]")
_MAX_CHARS = 128


@contextmanager
def log_scope(**fields: str) -> Iterator[None]:
    """A new scope holding ``fields``, for as long as the block runs."""
    token = _SCOPE.set({})
    note(**fields)
    try:
        yield
    finally:
        _SCOPE.reset(token)


def note(**fields: str | None) -> None:
    """Set ``fields`` on the open scope, None taking one off; nothing outside one."""
    scope = _SCOPE.get()
    if scope is None:
        return
    for key, value in fields.items():
        if value is None:
            scope.pop(key, None)
        else:
            scope[key] = _UNSAFE.sub("_", value)[:_MAX_CHARS]


class ContextFormatter(logging.Formatter):
    """Time, logger, level and message, then the open scope; the traceback,
    when there is one, follows on the next lines."""

    def __init__(self) -> None:
        super().__init__("%(asctime)s %(name)s %(levelname)s %(message)s")

    def formatMessage(self, record: logging.LogRecord) -> str:  # noqa: N802 - logging's name
        line = super().formatMessage(record)
        scope = _SCOPE.get()
        if not scope:
            return line
        return f"{line} [{' '.join(f'{k}={v}' for k, v in scope.items())}]"


def log_to_stderr(level: int) -> None:
    """The process's root handler, at ``level``; a second call changes nothing,
    and a handler someone else set (a test runner's) is left as it is."""
    root = logging.getLogger()
    if root.handlers:
        return
    handler = logging.StreamHandler()
    handler.setFormatter(ContextFormatter())
    root.addHandler(handler)
    root.setLevel(level)
