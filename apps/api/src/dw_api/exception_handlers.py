"""Maps kernel error taxonomy onto the unified HTTP error schema."""

from __future__ import annotations

import logging
import traceback

from fastapi import FastAPI, Request, Response
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from dw_api.dependencies.idempotency import IDEMPOTENCY_HEADER, ReplayedResponse
from dw_api.errors import ErrorResponse, status_for
from dw_kernel.errors import DWError, ErrorCode

_LOG = logging.getLogger(__name__)


def _raised_by(exc: BaseException) -> str:
    """Each error of the chain by type and line of code. Not its text: a
    provider's or a validator's can quote the mail or the row it was given."""
    said: list[str] = []
    at: BaseException | None = exc
    while at is not None:
        frames = traceback.extract_tb(at.__traceback__)
        where = f" at {frames[-1].filename}:{frames[-1].lineno}" if frames else ""
        said.append(f"{type(at).__name__}{where}")
        at = at.__cause__ or (None if at.__suppress_context__ else at.__context__)
    return " from ".join(said)


def register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(ReplayedResponse)
    async def handle_replay(request: Request, exc: ReplayedResponse) -> Response:
        """Return what the first request returned, byte for byte.

        The handler never ran, so there is nothing to serialise: the stored body
        is sent back as it was stored. The header is echoed so a client (or a
        proxy log) can tell a replay from a first attempt.
        """
        stored = exc.response
        headers = {IDEMPOTENCY_HEADER: request.headers.get(IDEMPOTENCY_HEADER, "")}
        if stored.body is None:
            return Response(status_code=stored.status_code, headers=headers)
        return JSONResponse(status_code=stored.status_code, content=stored.body, headers=headers)

    @app.exception_handler(RequestValidationError)
    async def handle_request_validation(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        """FastAPI's own 422, without the value that failed.

        FastAPI echoes each refused value back as ``input``, so a body a
        model refused (a price typed into a correction, a field the model
        forbids) returned the price in the error. The caller sent it and has
        it; a proxy log, an error tracker or a screenshot of the response
        need not. Where it failed (``loc``), why (``type``, ``msg``) and the
        constraint (``ctx``) stay: they are the schema's, not the caller's.
        """
        errors = [{k: v for k, v in error.items() if k != "input"} for error in exc.errors()]
        return JSONResponse(status_code=422, content={"detail": jsonable_encoder(errors)})

    @app.exception_handler(DWError)
    async def handle_dw_error(request: Request, exc: DWError) -> JSONResponse:
        body = ErrorResponse(
            code=exc.code.value,
            message=exc.message,
            details={k: str(v) for k, v in exc.details.items()},
            request_id=getattr(request.state, "request_id", None),
        )
        status = status_for(exc.code)
        if status >= 500:
            # The screen shows its request id for these (`error-message.ts`),
            # so the log must hold a line under that id.
            _LOG.error("%s answered %d: %s", exc.code.value, status, _raised_by(exc))
        # Every 401 names the scheme that would satisfy it (RFC 9110 15.5.2).
        headers = {"WWW-Authenticate": "Bearer"} if status == 401 else None
        return JSONResponse(status_code=status, content=body.model_dump(), headers=headers)

    @app.exception_handler(Exception)
    async def handle_unexpected(request: Request, exc: Exception) -> JSONResponse:
        # Reached only by an error a middleware raised: a route's error is
        # caught inside CORS by `UnexpectedErrorMiddleware` (Sales defect A).
        return internal_error_response(request)


# What a person reads for a 500 (UAT 2026-12-09: "internal error" told them
# nothing). It names no cause, so it leaks no internals; the web adds the
# request id to look the failure up by.
INTERNAL_ERROR_SENTENCE = (
    "Hệ thống gặp lỗi ngoài dự kiến nên chưa làm được việc này. Thử lại sau;"
    " nếu vẫn lỗi, gửi mã yêu cầu cho quản trị viên."
)


def internal_error_response(request: Request) -> JSONResponse:
    """The one 500 body: taxonomy code only, never internals."""
    body = ErrorResponse(
        code=ErrorCode.INTERNAL.value,
        message=INTERNAL_ERROR_SENTENCE,
        request_id=getattr(request.state, "request_id", None),
    )
    return JSONResponse(status_code=500, content=body.model_dump())
