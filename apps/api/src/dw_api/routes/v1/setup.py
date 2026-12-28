"""First setup: /api/v1/setup/* — the first Platform Operator from the portal.

There is no operator yet to authorize anyone, so the one-time code printed on
the host (``scripts/setup_code.py``) is the authorization, checked by the
services in ``first_setup.py``. Tenant-less like /platform, on the provisioner
engine, and mounted with it.

- ``GET /status`` answers anyone, signed in or not: whether setup is open is
  what the public /setup page and a fresh install's first visitor need, and
  it says nothing else (Jenkins shows its unlock page the same way).
- ``POST /account`` is public too: without AD the first administrator has no
  account to sign in with. It makes one when the code matches and no operator
  exists, and leaves the code in place for the claim.
- ``POST /claim`` needs a verified identity: the caller becomes the operator,
  and the first company, named in the body, is made where none exists, with
  the caller its org admin.

No ``Idempotency-Key``, like every /platform mutation: that store is keyed by
tenant, a repeated claim is refused by the claim itself (the code is gone),
and a repeated account meets the account it made.
"""

from __future__ import annotations

from fastapi import APIRouter, Response
from pydantic import BaseModel, ConfigDict, Field

from dw_api.bootstrap import ApiContainer
from dw_api.dependencies.auth import RequireVerifiedIdentity
from dw_api.dependencies.services import RequireContainer
from dw_kernel.errors import InfrastructureError
from dw_platform.application.first_setup import FirstAccountService, FirstSetupService

router = APIRouter(prefix="/setup", tags=["setup"])


class SetupStatusView(BaseModel):
    needs_setup: bool


class ClaimSetupRequest(BaseModel):
    # Twelve symbols, typed with dashes or spaces at will; the bound is only
    # there to refuse a body that is plainly not a code.
    code: str = Field(min_length=1, max_length=64)
    # The first company's name, bounded as /platform's form bounds it; blank
    # is the service's to refuse, before the code is touched.
    company_name: str = Field(min_length=1, max_length=200)


class FirstAccountRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str = Field(min_length=1, max_length=64)
    display_name: str = Field(min_length=1, max_length=200)
    # The address's form is the service's to check (`is_email_address`), one
    # rule with the rest of the platform; the bound refuses a plain flood.
    email: str = Field(min_length=3, max_length=254)
    # The realm's password policy decides strength; this only bounds the body.
    password: str = Field(min_length=1, max_length=256)


def _service(container: ApiContainer) -> FirstSetupService:
    if container.first_setup is None:
        raise InfrastructureError("first setup is not configured")
    return container.first_setup


def _first_account(container: ApiContainer) -> FirstAccountService:
    if container.first_account is None:
        raise InfrastructureError(
            "Máy chủ này chưa bật tạo tài khoản đăng nhập (thiếu cấu hình Keycloak"
            " dw-accounts). Hãy báo đơn vị vận hành.",
            details={"reason_code": "login_accounts_not_configured"},
        )
    return container.first_account


@router.get("/status", response_model=SetupStatusView)
async def setup_status(container: RequireContainer) -> SetupStatusView:
    """Public: whether this deployment waits for its first operator."""
    return SetupStatusView(needs_setup=await _service(container).needs_setup())


@router.post("/account", status_code=204)
async def create_first_account(
    body: FirstAccountRequest,
    response: Response,
    container: RequireContainer,
) -> None:
    """Public: the first administrator's sign-in account, with the setup code."""
    # Nothing here is cached: the body carried a password.
    response.headers["Cache-Control"] = "no-store"
    await _first_account(container).create(
        typed_code=body.code,
        display_name=body.display_name,
        email=body.email,
        password=body.password,
    )


@router.post("/claim", status_code=204)
async def claim_setup(
    body: ClaimSetupRequest,
    identity: RequireVerifiedIdentity,
    container: RequireContainer,
) -> None:
    service = _service(container)
    if container.identity_bootstrap is None:
        raise InfrastructureError("identity bootstrap is not configured")
    principal = (await container.identity_bootstrap.bootstrap(identity)).principal_id
    await service.claim(
        principal_id=principal, typed_code=body.code, company_name=body.company_name
    )
