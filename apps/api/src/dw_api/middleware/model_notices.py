"""Model-notice middleware: a response names the model steps it sent to the
model while answering, and how each answered (`dw_agent_runtime.model.notices`),
so the web can tell the person who asked .

The header carries ``<step>=<result>`` pairs, comma-separated, the result
``ok`` or the error's class: code-made ASCII only, never the provider's
words. Absent when no step was sent to the model.
"""

from __future__ import annotations

from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import Response

from dw_agent_runtime.model.notices import collecting

MODEL_NOTICE_HEADER = "X-DW-Model-Steps"


class ModelNoticeMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        # `call_next` runs the route in a task that copies this context, so
        # the route appends to the very list opened here.
        with collecting() as notices:
            response = await call_next(request)
        pairs = [f"{n.step}={n.result}" for n in notices]
        value = ", ".join(p for p in pairs if p.isascii() and p.isprintable())
        if value:
            response.headers[MODEL_NOTICE_HEADER] = value
        return response
