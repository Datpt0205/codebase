"""/api/v1/setup: the first operator from the portal, over the real service.

The store is the in-memory one; the routes' authentication and the service's
refusals run for real. The claim is the authorization path, so its refusals
are asserted here at the route: no token, a wrong code, no code, a second
claim. The first account is made by a caller with no token at all, so every
refusal of it is asserted here too: a wrong code, no code, an operator in
place, an email with an account, no accounts client.
"""

from __future__ import annotations

import uuid

import httpx
import pytest
from asgi_lifespan import LifespanManager

from dw_api.bootstrap import ApiContainer
from dw_api.health import CheckState, HealthService
from dw_api.main import create_app
from dw_api.settings import ApiSettings
from dw_kernel.ports import SystemClock, Uuid4Generator
from dw_platform.adapters.identity.dev_token import DevTokenVerifier
from dw_platform.application.authorization import ScopeAuthorizationService
from dw_platform.application.entitlement import DEFAULT_PLANS, PlanEntitlementService
from dw_platform.application.first_setup import (
    ACCOUNT_EXISTS,
    CODE_REFUSED,
    COMPANY_NAME_REQUIRED,
    FirstAccountService,
    FirstSetupService,
)
from dw_platform.application.identity_bootstrap import BootstrapView
from dw_platform.application.provisioning import NewTenant, ProvisioningContext
from dw_platform.domain.setup_code import setup_code_hash
from dw_platform.testing.first_setup import MemoryFirstSetupStore, SetupState
from dw_platform.testing.login_accounts import HeldAccount, MemoryLoginAccounts

pytestmark = pytest.mark.unit

SECRET = "unit-test-secret-0123456789abcdef"
PRINCIPAL = uuid.uuid4()
CODE = "ABCD-EFGH-JKMN"


class FakeBootstrap:
    """Resolves every token to PRINCIPAL, a signed-in person with no workspace."""

    async def bootstrap(self, identity: object) -> BootstrapView:
        return BootstrapView(
            principal_id=PRINCIPAL,
            subject="dev|it",
            email="it@site.local",
            display_name="IT",
            memberships=(),
        )


class Companies:
    """`FirstCompanyPort`, recording each first company the claim asks for
    (what it makes is `ProvisioningService`'s, tested in dw_platform)."""

    def __init__(self) -> None:
        self.asked: list[tuple[uuid.UUID, str]] = []

    async def create_first_company(
        self, context: ProvisioningContext, *, name: str
    ) -> NewTenant | None:
        self.asked.append((context.principal_id, name))
        return None if len(self.asked) > 1 else NewTenant(uuid.uuid4(), uuid.uuid4(), "c", name)


def make_container(
    store: MemoryFirstSetupStore,
    accounts: MemoryLoginAccounts | None = None,
    companies: Companies | None = None,
) -> ApiContainer:
    async def ok_probe() -> CheckState:
        return "ok"

    return ApiContainer(
        settings=ApiSettings(profile="test", dev_secret=SECRET),
        engine=None,
        health_service=HealthService(probes={"database": ok_probe}),
        token_verifier=DevTokenVerifier(SECRET),
        access_context_factory=None,
        identity_bootstrap=FakeBootstrap(),
        uow_factory=None,
        authorization=ScopeAuthorizationService(),
        entitlement=PlanEntitlementService(DEFAULT_PLANS),
        first_setup=FirstSetupService(
            store=store,
            companies=companies or Companies(),
            clock=SystemClock(),
            ids=Uuid4Generator(),
        ),
        first_account=None
        if accounts is None
        else FirstAccountService(
            store=store, accounts=accounts, clock=SystemClock(), ids=Uuid4Generator()
        ),
    )


def _auth() -> dict[str, str]:
    token = DevTokenVerifier(SECRET).issue("dev|it", email="it@site.local")
    return {"Authorization": f"Bearer {token}"}


async def _request(
    store: MemoryFirstSetupStore,
    method: str,
    path: str,
    *,
    signed_in: bool = True,
    json: object = None,
    accounts: MemoryLoginAccounts | None = None,
    companies: Companies | None = None,
) -> httpx.Response:
    app = create_app(make_container(store, accounts, companies))
    async with LifespanManager(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            return await client.request(
                method, path, headers=_auth() if signed_in else {}, json=json
            )


def _open() -> MemoryFirstSetupStore:
    return MemoryFirstSetupStore(SetupState(code_hash=setup_code_hash(CODE)))


async def test_an_unauthenticated_claim_is_refused() -> None:
    store = _open()
    response = await _request(
        store,
        "POST",
        "/api/v1/setup/claim",
        signed_in=False,
        json={"code": CODE, "company_name": "the customer"},
    )
    assert response.status_code == 401
    assert response.json()["code"] == "unauthenticated"
    assert store.committed.operators == {}
    assert store.committed.code_hash == setup_code_hash(CODE)


@pytest.mark.parametrize("signed_in", [False, True], ids=["no-token", "signed-in"])
async def test_status_answers_with_or_without_a_token(signed_in: bool) -> None:
    response = await _request(_open(), "GET", "/api/v1/setup/status", signed_in=signed_in)
    assert response.status_code == 200
    assert response.json() == {"needs_setup": True}


async def test_status_says_setup_is_open_with_a_code_and_no_operator() -> None:
    response = await _request(_open(), "GET", "/api/v1/setup/status")
    assert response.status_code == 200
    assert response.json() == {"needs_setup": True}


async def test_status_says_closed_once_an_operator_exists() -> None:
    store = MemoryFirstSetupStore(
        SetupState(code_hash=setup_code_hash(CODE), operators={uuid.uuid4(): "x"})
    )
    response = await _request(store, "GET", "/api/v1/setup/status")
    assert response.json() == {"needs_setup": False}


async def test_the_right_code_makes_the_caller_the_first_operator_and_the_company() -> None:
    store, companies = _open(), Companies()
    response = await _request(
        store,
        "POST",
        "/api/v1/setup/claim",
        json={"code": "abcd efgh jkmn", "company_name": " the customer "},
        companies=companies,
    )
    assert response.status_code == 204
    assert list(store.committed.operators) == [PRINCIPAL]
    assert store.committed.code_hash is None
    # For the caller the token resolved to, never one the body names.
    assert companies.asked == [(PRINCIPAL, "the customer")]


@pytest.mark.parametrize(
    "body",
    [{"code": CODE}, {"code": CODE, "company_name": ""}, {"code": CODE, "company_name": "   "}],
    ids=["missing", "empty", "blank"],
)
async def test_a_claim_without_a_company_name_is_refused_and_keeps_the_code(
    body: dict[str, str],
) -> None:
    store, companies = _open(), Companies()
    response = await _request(store, "POST", "/api/v1/setup/claim", json=body, companies=companies)
    assert response.status_code == 422
    if body.get("company_name"):
        assert response.json()["message"] == COMPANY_NAME_REQUIRED
    assert store.committed.code_hash == setup_code_hash(CODE)
    assert store.committed.operators == {}
    assert companies.asked == []


async def test_a_refused_claim_makes_no_company() -> None:
    other = uuid.uuid4()
    store = MemoryFirstSetupStore(
        SetupState(code_hash=setup_code_hash(CODE), operators={other: "x"})
    )
    companies = Companies()
    response = await _request(
        store,
        "POST",
        "/api/v1/setup/claim",
        json={"code": CODE, "company_name": "Kẻ lạ"},
        companies=companies,
    )
    assert response.status_code == 409
    assert companies.asked == []


async def test_a_wrong_code_and_no_code_get_one_answer() -> None:
    wrong = await _request(
        _open(),
        "POST",
        "/api/v1/setup/claim",
        json={"code": "AAAA-AAAA-AAAA", "company_name": "the customer"},
    )
    missing = await _request(
        MemoryFirstSetupStore(),
        "POST",
        "/api/v1/setup/claim",
        json={"code": "AAAA-AAAA-AAAA", "company_name": "the customer"},
    )
    assert wrong.status_code == missing.status_code == 409
    strip = {"request_id"}
    assert {k: v for k, v in wrong.json().items() if k not in strip} == {
        k: v for k, v in missing.json().items() if k not in strip
    }
    assert wrong.json()["code"] == "conflict"


async def test_a_claim_once_set_up_is_refused_and_changes_nothing() -> None:
    other = uuid.uuid4()
    store = MemoryFirstSetupStore(
        SetupState(code_hash=setup_code_hash(CODE), operators={other: "x"})
    )
    response = await _request(
        store, "POST", "/api/v1/setup/claim", json={"code": CODE, "company_name": "the customer"}
    )
    assert response.status_code == 409
    assert list(store.committed.operators) == [other]


async def test_an_empty_code_is_refused_before_the_service() -> None:
    store = _open()
    response = await _request(
        store, "POST", "/api/v1/setup/claim", json={"code": "", "company_name": "the customer"}
    )
    assert response.status_code == 422
    assert store.committed.code_hash == setup_code_hash(CODE)


# ---- the first account: public, the code is the authorization ---------------

ACCOUNT = {
    "code": CODE,
    "display_name": "Phạm Thị Lan",
    "email": "it.head@site.example",
    "password": "Chosen-Pw-123",
}


async def _account(
    store: MemoryFirstSetupStore, accounts: MemoryLoginAccounts, **changes: str
) -> httpx.Response:
    return await _request(
        store,
        "POST",
        "/api/v1/setup/account",
        signed_in=False,
        json={**ACCOUNT, **changes},
        accounts=accounts,
    )


async def test_the_right_code_makes_the_account_without_a_token_and_keeps_the_code() -> None:
    store, accounts = _open(), MemoryLoginAccounts()

    response = await _account(store, accounts, code="abcd-efgh-jkmn")

    assert response.status_code == 204
    assert response.headers["Cache-Control"] == "no-store"
    assert accounts.held == {
        "it.head@site.example": HeldAccount(None, "Chosen-Pw-123", temporary=False)
    }
    assert store.committed.code_hash == setup_code_hash(CODE)
    assert store.committed.operators == {}
    assert [a["action"] for a in store.committed.audits] == ["platform.setup.first_account"]


async def test_a_wrong_code_and_no_code_make_no_account_and_answer_alike() -> None:
    wrong_accounts, missing_accounts = MemoryLoginAccounts(), MemoryLoginAccounts()
    wrong = await _account(_open(), wrong_accounts, code="AAAA-AAAA-AAAA")
    missing = await _account(MemoryFirstSetupStore(), missing_accounts)

    assert wrong.status_code == missing.status_code == 409
    strip = {"request_id"}
    assert {k: v for k, v in wrong.json().items() if k not in strip} == {
        k: v for k, v in missing.json().items() if k not in strip
    }
    assert wrong.json()["message"] == CODE_REFUSED
    assert wrong_accounts.calls == missing_accounts.calls == 0


async def test_once_an_operator_exists_the_right_code_makes_no_account() -> None:
    store = MemoryFirstSetupStore(
        SetupState(code_hash=setup_code_hash(CODE), operators={uuid.uuid4(): "x"})
    )
    accounts = MemoryLoginAccounts()

    response = await _account(store, accounts)

    assert response.status_code == 409
    assert response.json()["message"] == CODE_REFUSED
    assert accounts.calls == 0
    assert store.committed.audits == []


async def test_an_email_with_an_account_is_told_to_sign_in() -> None:
    store = _open()
    accounts = MemoryLoginAccounts(
        held={"it.head@site.example": HeldAccount(None, "theirs", temporary=False)}
    )

    response = await _account(store, accounts, email="IT.Head@site.example")

    assert response.status_code == 409
    assert response.json()["message"] == ACCOUNT_EXISTS
    assert accounts.held["it.head@site.example"].password == "theirs"
    assert store.committed.audits == []


async def test_without_the_accounts_client_the_account_route_is_refused() -> None:
    store = _open()
    response = await _request(store, "POST", "/api/v1/setup/account", signed_in=False, json=ACCOUNT)
    assert response.status_code == 503
    assert response.json()["details"]["reason_code"] == "login_accounts_not_configured"


@pytest.mark.parametrize(
    "changes",
    [
        {"code": ""},
        {"code": "A" * 65},
        {"display_name": ""},
        {"display_name": "A" * 201},
        {"email": "a@"},
        {"password": ""},
        {"password": "p" * 257},
    ],
)
async def test_a_body_out_of_bounds_is_refused_before_the_service(changes: dict[str, str]) -> None:
    accounts = MemoryLoginAccounts()
    response = await _account(_open(), accounts, **changes)
    assert response.status_code == 422
    assert accounts.calls == 0


async def test_an_unknown_field_is_refused() -> None:
    accounts = MemoryLoginAccounts()
    response = await _request(
        _open(),
        "POST",
        "/api/v1/setup/account",
        signed_in=False,
        json={**ACCOUNT, "tenant_id": str(uuid.uuid4())},
        accounts=accounts,
    )
    assert response.status_code == 422
    assert accounts.calls == 0


async def test_a_refused_body_does_not_echo_the_password() -> None:
    password = "Secret-" + "x" * 250
    response = await _account(_open(), MemoryLoginAccounts(), password=password)
    assert response.status_code == 422
    assert password not in response.text
