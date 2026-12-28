"""The setup code and the first operator's claim, over the in-memory store
(``dw_platform.testing.first_setup``), which rolls a refused claim back as the
SQL transaction does."""

from __future__ import annotations

import hashlib
import logging
import uuid
from datetime import UTC, datetime

import pytest

from dw_kernel.errors import ConflictError, DomainError
from dw_kernel.ports import Uuid4Generator
from dw_platform.application.first_setup import (
    ACCOUNT_EXISTS,
    ALREADY_SET_UP,
    CODE_REFUSED,
    COMPANY_NAME_REQUIRED,
    FIRST_ACCOUNT_ACTION,
    FIRST_CLAIM_ACTION,
    FIRST_OPERATOR_NOTE,
    INVALID_EMAIL,
    FirstAccountService,
    FirstSetupService,
    issue_setup_code,
)
from dw_platform.application.provisioning import NewTenant, ProvisioningContext
from dw_platform.domain.audit import system_actor
from dw_platform.domain.setup_code import (
    ALPHABET,
    LENGTH,
    new_setup_code,
    normalise,
    setup_code_hash,
    setup_code_matches,
)
from dw_platform.testing.first_setup import MemoryFirstSetupStore, SetupState
from dw_platform.testing.login_accounts import HeldAccount, MemoryLoginAccounts

pytestmark = pytest.mark.unit

NOW = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)
PERSON = uuid.uuid4()


class FixedClock:
    def now(self) -> datetime:
        return NOW


class Companies:
    """`FirstCompanyPort`, recording each first company asked for; it makes
    one only while none exists, as `ProvisioningService` does."""

    def __init__(self, *, exists: bool = False, fails: bool = False) -> None:
        self.exists = exists
        self.fails = fails
        self.asked: list[tuple[uuid.UUID, str]] = []

    async def create_first_company(
        self, context: ProvisioningContext, *, name: str
    ) -> NewTenant | None:
        self.asked.append((context.principal_id, name))
        if self.fails:
            raise ConnectionError("the provisioner's database went away")
        if self.exists:
            return None
        self.exists = True
        return NewTenant(uuid.uuid4(), uuid.uuid4(), "made", name)


def _service(store: MemoryFirstSetupStore, companies: Companies | None = None) -> FirstSetupService:
    return FirstSetupService(
        store=store, companies=companies or Companies(), clock=FixedClock(), ids=Uuid4Generator()
    )


# ---- the code --------------------------------------------------------------


def test_a_new_code_is_twelve_unambiguous_symbols_in_three_groups() -> None:
    code = new_setup_code()
    groups = code.split("-")
    assert [len(g) for g in groups] == [4, 4, 4]
    assert len("".join(groups)) == LENGTH
    assert set("".join(groups)) <= set(ALPHABET)
    assert not set("0O1IL") & set(ALPHABET)
    assert len({new_setup_code() for _ in range(50)}) == 50


def test_typing_is_forgiving_about_case_dashes_and_spaces() -> None:
    assert normalise(" abcd-efgh  jkmn\t") == "ABCDEFGHJKMN"
    stored = setup_code_hash("ABCD-EFGH-JKMN")
    for typed in ("abcd-efgh-jkmn", "ABCDEFGHJKMN", "abcd efgh jkmn", " ABCD - EFGH - JKMN "):
        assert setup_code_matches(typed, stored), typed
    assert not setup_code_matches("ABCD-EFGH-JKMP", stored)


def test_only_the_sha256_of_the_normalised_code_is_stored() -> None:
    assert setup_code_hash("abcd-efgh-jkmn") == hashlib.sha256(b"ABCDEFGHJKMN").hexdigest()


# ---- issuing it --------------------------------------------------------------


async def test_issuing_replaces_the_code_while_no_operator_exists() -> None:
    store = MemoryFirstSetupStore()
    first = await issue_setup_code(store)
    assert first.code is not None and first.operator_count == 0
    assert store.committed.code_hash == setup_code_hash(first.code)

    second = await issue_setup_code(store)
    assert second.code is not None and second.code != first.code
    assert store.committed.code_hash == setup_code_hash(second.code)


async def test_issuing_writes_nothing_once_an_operator_exists() -> None:
    store = MemoryFirstSetupStore(
        SetupState(code_hash=None, operators={PERSON: "x", uuid.uuid4(): "y"})
    )
    issued = await issue_setup_code(store)
    assert (issued.code, issued.operator_count) == (None, 2)
    assert store.committed.code_hash is None


# ---- whether setup is open ---------------------------------------------------


async def test_setup_is_open_only_with_a_code_and_no_operator() -> None:
    assert not await _service(MemoryFirstSetupStore()).needs_setup()
    assert await _service(
        MemoryFirstSetupStore(SetupState(code_hash=setup_code_hash("A")))
    ).needs_setup()
    done = MemoryFirstSetupStore(
        SetupState(code_hash=setup_code_hash("A"), operators={PERSON: "x"})
    )
    assert not await _service(done).needs_setup()


# ---- claiming it -------------------------------------------------------------


async def test_the_right_code_makes_the_first_operator_takes_the_code_and_audits() -> None:
    store = MemoryFirstSetupStore()
    issued = await issue_setup_code(store)
    assert issued.code is not None

    await _service(store).claim(
        principal_id=PERSON, typed_code=issued.code.lower(), company_name="Minh Long"
    )

    assert store.committed.operators == {PERSON: FIRST_OPERATOR_NOTE}
    assert store.committed.code_hash is None
    (audit,) = store.committed.audits
    assert (audit["actor_id"], audit["action"], audit["occurred_at"]) == (
        PERSON,
        FIRST_CLAIM_ACTION,
        NOW,
    )


async def test_a_wrong_code_is_refused_and_the_code_stays() -> None:
    store = MemoryFirstSetupStore()
    issued = await issue_setup_code(store)

    with pytest.raises(ConflictError) as refused:
        await _service(store).claim(
            principal_id=PERSON, typed_code="AAAA-AAAA-AAAA", company_name="Minh Long"
        )

    assert refused.value.message == CODE_REFUSED
    assert store.committed.operators == {}
    assert store.committed.audits == []
    assert issued.code is not None
    assert store.committed.code_hash == setup_code_hash(issued.code)


async def test_no_code_gets_the_same_answer_as_a_wrong_one() -> None:
    with pytest.raises(ConflictError) as refused:
        await _service(MemoryFirstSetupStore()).claim(
            principal_id=PERSON, typed_code="AAAA-AAAA-AAAA", company_name="Minh Long"
        )
    assert refused.value.message == CODE_REFUSED
    assert refused.value.details == {}


async def test_once_an_operator_exists_even_the_right_code_is_refused() -> None:
    other = uuid.uuid4()
    store = MemoryFirstSetupStore(
        SetupState(code_hash=setup_code_hash("ABCD-EFGH-JKMN"), operators={other: "x"})
    )

    with pytest.raises(ConflictError) as refused:
        await _service(store).claim(
            principal_id=PERSON, typed_code="ABCD-EFGH-JKMN", company_name="Minh Long"
        )

    assert refused.value.message == ALREADY_SET_UP
    assert store.committed.operators == {other: "x"}
    assert store.committed.audits == []


async def test_a_second_claim_with_the_same_code_is_refused() -> None:
    store = MemoryFirstSetupStore()
    issued = await issue_setup_code(store)
    assert issued.code is not None
    await _service(store).claim(
        principal_id=PERSON, typed_code=issued.code, company_name="Minh Long"
    )

    with pytest.raises(ConflictError):
        await _service(store).claim(
            principal_id=uuid.uuid4(), typed_code=issued.code, company_name="Khác"
        )
    assert list(store.committed.operators) == [PERSON]


# ---- the first company, made by the claim -----------------------------------


async def test_the_claim_makes_the_first_company_for_the_claimer() -> None:
    store = MemoryFirstSetupStore(SetupState(code_hash=setup_code_hash("ABCD-EFGH-JKMN")))
    companies = Companies()

    await _service(store, companies).claim(
        principal_id=PERSON, typed_code="ABCD-EFGH-JKMN", company_name="  Minh Long  "
    )

    assert companies.asked == [(PERSON, "Minh Long")]
    assert list(store.committed.operators) == [PERSON]


@pytest.mark.parametrize("blank", ["", "   ", "	"])
async def test_a_blank_company_name_is_refused_before_the_code_is_touched(blank: str) -> None:
    store = MemoryFirstSetupStore(SetupState(code_hash=setup_code_hash("ABCD-EFGH-JKMN")))
    companies = Companies()

    with pytest.raises(DomainError) as refused:
        await _service(store, companies).claim(
            principal_id=PERSON, typed_code="ABCD-EFGH-JKMN", company_name=blank
        )

    assert refused.value.message == COMPANY_NAME_REQUIRED
    assert store.committed.code_hash == setup_code_hash("ABCD-EFGH-JKMN")
    assert store.committed.operators == {}
    assert companies.asked == []


@pytest.mark.parametrize(
    ("state", "typed"),
    [
        (SetupState(code_hash=setup_code_hash("ABCD-EFGH-JKMN")), "AAAA-AAAA-AAAA"),
        (SetupState(code_hash=None), "ABCD-EFGH-JKMN"),
        (
            SetupState(code_hash=setup_code_hash("ABCD-EFGH-JKMN"), operators={PERSON: "x"}),
            "ABCD-EFGH-JKMN",
        ),
    ],
    ids=["wrong-code", "no-code", "operator-exists"],
)
async def test_a_refused_claim_makes_no_company(state: SetupState, typed: str) -> None:
    companies = Companies()

    with pytest.raises(ConflictError):
        await _service(MemoryFirstSetupStore(state), companies).claim(
            principal_id=uuid.uuid4(), typed_code=typed, company_name="Kẻ lạ"
        )

    assert companies.asked == []


async def test_a_second_claim_makes_no_second_company() -> None:
    store = MemoryFirstSetupStore()
    issued = await issue_setup_code(store)
    assert issued.code is not None
    companies = Companies()
    await _service(store, companies).claim(
        principal_id=PERSON, typed_code=issued.code, company_name="Minh Long"
    )

    with pytest.raises(ConflictError):
        await _service(store, companies).claim(
            principal_id=uuid.uuid4(), typed_code=issued.code, company_name="Thứ hai"
        )

    assert companies.asked == [(PERSON, "Minh Long")]


async def test_a_company_that_fails_to_be_made_leaves_the_claim_standing(
    caplog: pytest.LogCaptureFixture,
) -> None:
    store = MemoryFirstSetupStore(SetupState(code_hash=setup_code_hash("ABCD-EFGH-JKMN")))

    with caplog.at_level(logging.ERROR):
        await _service(store, Companies(fails=True)).claim(
            principal_id=PERSON, typed_code="ABCD-EFGH-JKMN", company_name="Minh Long"
        )

    assert list(store.committed.operators) == [PERSON]
    assert store.committed.code_hash is None
    assert "not the first company" in caplog.text


# ---- the first administrator's account (the public /setup page) -------------

CODE = "ABCD-EFGH-JKMN"


def _accounts(store: MemoryFirstSetupStore, accounts: MemoryLoginAccounts) -> FirstAccountService:
    return FirstAccountService(
        store=store, accounts=accounts, clock=FixedClock(), ids=Uuid4Generator()
    )


async def _make(
    store: MemoryFirstSetupStore,
    accounts: MemoryLoginAccounts,
    *,
    code: str = CODE,
    email: str = "IT.Head@Site.example ",
) -> None:
    await _accounts(store, accounts).create(
        typed_code=code, display_name=" Phạm Thị Lan ", email=email, password="Chosen-Pw-123"
    )


async def test_the_right_code_makes_a_permanent_tenantless_account_and_keeps_the_code() -> None:
    store = MemoryFirstSetupStore(SetupState(code_hash=setup_code_hash(CODE)))
    accounts = MemoryLoginAccounts()

    await _make(store, accounts, code="abcd efgh jkmn")

    assert accounts.held == {
        "it.head@site.example": HeldAccount(None, "Chosen-Pw-123", temporary=False)
    }
    # Checked, never taken: the person signs in next and claims it.
    assert store.committed.code_hash == setup_code_hash(CODE)
    assert store.committed.operators == {}
    (audit,) = store.committed.audits
    assert audit["action"] == FIRST_ACCOUNT_ACTION
    assert audit["actor_id"] == system_actor("first_setup").value
    assert audit["details"] == {"actor": "system:first_setup"}
    assert (audit["target_id"], audit["occurred_at"]) == ("it.head@site.example", NOW)


@pytest.mark.parametrize(
    "state",
    [
        SetupState(code_hash=setup_code_hash(CODE)),  # a wrong code, below
        SetupState(code_hash=None),  # no code at all
        SetupState(code_hash=setup_code_hash(CODE), operators={PERSON: "x"}),  # set up
    ],
    ids=["wrong-code", "no-code", "operator-exists"],
)
async def test_every_refusal_of_the_code_is_one_answer_and_reaches_no_provider(
    state: SetupState,
) -> None:
    store, accounts = MemoryFirstSetupStore(state), MemoryLoginAccounts()
    typed = "AAAA-AAAA-AAAA" if state.code_hash and not state.operators else CODE

    with pytest.raises(ConflictError) as refused:
        await _make(store, accounts, code=typed)

    assert (refused.value.message, refused.value.details) == (CODE_REFUSED, {})
    assert accounts.calls == 0
    assert store.committed.audits == []


async def test_an_email_with_an_account_is_told_to_sign_in_and_nothing_is_audited() -> None:
    store = MemoryFirstSetupStore(SetupState(code_hash=setup_code_hash(CODE)))
    accounts = MemoryLoginAccounts(
        held={"it.head@site.example": HeldAccount(None, "theirs", temporary=False)}
    )

    with pytest.raises(ConflictError) as refused:
        await _make(store, accounts)

    assert refused.value.message == ACCOUNT_EXISTS
    assert accounts.held["it.head@site.example"].password == "theirs"
    assert store.committed.audits == []


async def test_an_address_that_is_not_one_is_refused_before_the_provider() -> None:
    store = MemoryFirstSetupStore(SetupState(code_hash=setup_code_hash(CODE)))
    accounts = MemoryLoginAccounts()

    with pytest.raises(DomainError) as refused:
        await _make(store, accounts, email="not-an-address")

    assert refused.value.message == INVALID_EMAIL
    assert accounts.calls == 0
