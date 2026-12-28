"""The first Platform Operator, made from the portal with a one-time code.

A fresh site stack has no operator, and every operator screen is
operator-gated. Instead of an env file or a script that names a person, the
host prints a setup code (``issue_setup_code``, run as the migrator by
``scripts/setup_code.py``) and the first person to sign in and type it becomes
the first operator (``FirstSetupService.claim``, on the provisioner engine).

The claim decides in one transaction: the code is taken first (deleted, which
locks its row; a refusal rolls the delete back), so of two claims at once the
second waits, then finds the code gone and an operator in place, and is
refused. A wrong code and a missing code get one answer, so a
caller cannot learn which it was.

The claim also makes the deployment's first company, named
by the claimer, so the operator lands on /platform with it there and served
and nobody copies an id into `.env`. It is made after the claim's transaction
commits, by the provisioning service that /platform uses (one owner of what a
company is: its workspace, plan, service accounts, served binding, audit), and
the claimer becomes its org admin as /platform makes one. Never where a
company exists already. A blank name is refused before the code is touched.
A company that then fails to be made does not undo the claim: the failure is
logged and the operator makes it on /platform, as before this change.

Without AD the first administrator has no account to sign in with, and the
realm takes no self-registration. ``FirstAccountService`` makes that account
from the public "/setup" page: the same code is the
authorization, checked but not taken, so the person then signs in and claims
it as anyone with an account does.
"""

from __future__ import annotations

import logging
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol
from uuid import UUID

from dw_kernel.errors import ConflictError, DomainError
from dw_kernel.ports import IdGenerator, UtcClock
from dw_platform.application.provisioning import NewTenant, ProvisioningContext
from dw_platform.domain.audit import system_actor, system_actor_label
from dw_platform.domain.messages import is_email_address
from dw_platform.domain.setup_code import new_setup_code, setup_code_hash, setup_code_matches

_LOG = logging.getLogger(__name__)

FIRST_OPERATOR_NOTE = "first operator (setup code)"
FIRST_CLAIM_ACTION = "platform.operator.first_claim"
ALREADY_SET_UP = "DW đã được thiết lập. Hãy nhờ quản trị viên nền tảng cấp quyền cho bạn."
CODE_REFUSED = "Mã thiết lập không đúng hoặc không còn hiệu lực."
FIRST_ACCOUNT_ACTION = "platform.setup.first_account"
ACCOUNT_EXISTS = "Đã có tài khoản với email này: đăng nhập rồi nhập mã thiết lập."
INVALID_EMAIL = "Email không hợp lệ."
NAME_REQUIRED = "Họ và tên là bắt buộc."
COMPANY_NAME_REQUIRED = "Tên công ty là bắt buộc."
# No person exists yet to act: the account is made by whoever holds the code,
# and the audit says so with a fixed non-person actor, as a lane's does.
SETUP_ACTOR = "first_setup"


class SetupClaimPort(Protocol):
    """One claim's transaction. It commits when the block ends cleanly and
    rolls back when it raises."""

    async def take_code_hash(self) -> str | None:
        """Delete the code and return its hash; None when there is none. The
        row stays locked until the transaction ends, and the delete stands
        only if it commits."""
        ...

    async def operator_count(self) -> int: ...

    async def make_first_operator(
        self, *, user_id: UUID, note: str, audit_id: UUID, action: str, occurred_at: datetime
    ) -> None:
        """Add the operator and append the provisioning audit row."""
        ...


class FirstCompanyPort(Protocol):
    """Who makes the first company: `ProvisioningService`."""

    async def create_first_company(
        self, context: ProvisioningContext, *, name: str
    ) -> NewTenant | None:
        """The company, ``context``'s person its org admin; None where any
        company exists already."""
        ...


class FirstSetupStorePort(Protocol):
    """What the portal asks: whether setup is open, and to claim it."""

    async def operator_count(self) -> int: ...

    async def has_code(self) -> bool: ...

    def claiming(self) -> AbstractAsyncContextManager[SetupClaimPort]: ...


class SetupCodeIssuerPort(Protocol):
    """What the host's script does, as the migrator: the provisioner holds no
    INSERT on the code, so a compromised API cannot mint one."""

    async def operator_count(self) -> int: ...

    async def replace_code(self, code_hash: str) -> None:
        """Store this hash as the one code, replacing any earlier one."""
        ...


@dataclass(frozen=True, slots=True)
class SetupCodeIssue:
    operator_count: int
    # The code to show once, or None when setup is already done.
    code: str | None


async def issue_setup_code(store: SetupCodeIssuerPort) -> SetupCodeIssue:
    """A fresh code while no operator exists; nothing once one does."""
    count = await store.operator_count()
    if count:
        return SetupCodeIssue(operator_count=count, code=None)
    code = new_setup_code()
    await store.replace_code(setup_code_hash(code))
    return SetupCodeIssue(operator_count=0, code=code)


@dataclass(frozen=True)
class FirstSetupService:
    store: FirstSetupStorePort
    companies: FirstCompanyPort
    clock: UtcClock
    ids: IdGenerator

    async def needs_setup(self) -> bool:
        """True while no operator exists and a code waits to be typed."""
        return await self.store.operator_count() == 0 and await self.store.has_code()

    async def claim(self, *, principal_id: UUID, typed_code: str, company_name: str) -> None:
        """Make ``principal_id`` the first operator if ``typed_code`` is the
        code, then the first company, ``company_name``, where none exists."""
        name = company_name.strip()
        if not name:
            raise DomainError(COMPANY_NAME_REQUIRED)
        async with self.store.claiming() as tx:
            stored = await tx.take_code_hash()
            if await tx.operator_count():
                raise ConflictError(ALREADY_SET_UP)
            if stored is None or not setup_code_matches(typed_code, stored):
                raise ConflictError(CODE_REFUSED)
            await tx.make_first_operator(
                user_id=principal_id,
                note=FIRST_OPERATOR_NOTE,
                audit_id=self.ids.new_uuid(),
                action=FIRST_CLAIM_ACTION,
                occurred_at=self.clock.now(),
            )
        try:
            await self.companies.create_first_company(
                ProvisioningContext(principal_id=principal_id), name=name
            )
        except Exception:
            # The claim stands; the company is made on /platform instead.
            _LOG.exception("first setup made the operator but not the first company")


class FirstAccountPort(Protocol):
    """The identity provider, asked for one thing: the first administrator's
    sign-in account, before any person or operator exists."""

    async def create_first_account(self, *, email: str, display_name: str, password: str) -> None:
        """An enabled account, its email verified, signing in with ``password``
        as chosen (not temporary), owned by no tenant. ConflictError when the
        email has an account; DomainError when the provider refuses the
        password or the name, with a sentence the person can act on."""
        ...


class FirstAccountStorePort(Protocol):
    """What the account's check reads, and its audit row. Never takes the code."""

    async def operator_count(self) -> int: ...

    async def code_hash(self) -> str | None: ...

    async def record_first_account(
        self,
        *,
        audit_id: UUID,
        actor_id: UUID,
        email: str,
        action: str,
        details: dict[str, object],
        occurred_at: datetime,
    ) -> None:
        """Append the provisioning audit row for the account made."""
        ...


@dataclass(frozen=True)
class FirstAccountService:
    store: FirstAccountStorePort
    accounts: FirstAccountPort
    clock: UtcClock
    ids: IdGenerator

    async def create(
        self, *, typed_code: str, display_name: str, email: str, password: str
    ) -> None:
        """The first administrator's account, while setup is open and the code
        matches. Every refusal of the code answers alike, an operator in place
        included: the caller is not signed in, and the code is all it shows.

        The identity provider is outside any transaction, so the audit row is
        written after it answers: an account whose audit write then fails
        exists unaudited, and a retry meets ACCOUNT_EXISTS."""
        if await self.store.operator_count():
            raise ConflictError(CODE_REFUSED)
        stored = await self.store.code_hash()
        if stored is None or not setup_code_matches(typed_code, stored):
            raise ConflictError(CODE_REFUSED)
        name = display_name.strip()
        address = email.strip().lower()
        if not name:
            raise DomainError(NAME_REQUIRED)
        if not is_email_address(address):
            raise DomainError(INVALID_EMAIL)
        try:
            await self.accounts.create_first_account(
                email=address, display_name=name, password=password
            )
        except ConflictError as exc:
            raise ConflictError(
                ACCOUNT_EXISTS, details={"reason_code": "login_account_exists"}
            ) from exc
        await self.store.record_first_account(
            audit_id=self.ids.new_uuid(),
            actor_id=system_actor(SETUP_ACTOR).value,
            email=address,
            action=FIRST_ACCOUNT_ACTION,
            details={"actor": system_actor_label(SETUP_ACTOR)},
            occurred_at=self.clock.now(),
        )
