"""The typed blocks a chat sends under an answer: one
schema, a discriminated union on ``type``, round-tripped through a store
and exported for the frame."""

from __future__ import annotations

import json
import uuid
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest
from pydantic import ValidationError

from dw_kernel.errors import DomainError
from dw_platform.domain.chat_blocks import (
    BLOCKS_PER_TURN,
    CHAT_BLOCKS,
    CHOICE_OPTIONS,
    ChatBlock,
    ChatCardBlock,
    ChatChoiceBlock,
    ChatChoiceOption,
    ChatConfirmBlock,
    ChatDateField,
    ChatDecisionBlock,
    ChatFileBlock,
    ChatFormBlock,
    ChatQuantityField,
    ChatTableBlock,
    ChatTextField,
    as_line,
    blocks_from_stored,
    blocks_stored,
    chat_blocks_schema,
)

pytestmark = pytest.mark.unit

REPO = Path(__file__).resolve().parents[5]
HASH = "ab12" * 16

EVERY = (
    ChatCardBlock(
        type="card",
        title="PO NRV-PO-26-0457",
        fields=[],
        link="/sales/orders/7c1d",
    ),
    ChatConfirmBlock(
        type="confirm",
        statement="Giao hồ sơ cho Hoàng Thị Diệu?",
        subject_version=4,
        content_hash=HASH,
        label="Giao cho Hoàng Thị Diệu",
    ),
    ChatChoiceBlock(
        type="choice",
        prompt="Chọn người nhận",
        options=[
            ChatChoiceOption(label="Lâm Minh Khoa", value="9a7e"),
            ChatChoiceOption(label="Nguyễn Văn Khoa", value="1f02"),
        ],
    ),
    ChatTableBlock(type="table", columns=["Dòng", "Mã hàng"], rows=[["1", "NRV-01"]]),
    ChatDecisionBlock(
        type="decision",
        approval_id=uuid.UUID(int=7),
        approval_type="sales.order.cross_check",
        statement="Kiểm chéo PO NRV-PO-26-0457 (phiên bản 6).",
        subject_version=6,
        requires_comment=True,
        approve_label="Kiểm chéo đạt",
        return_label="Trả lại",
    ),
    ChatFormBlock(
        type="form",
        subject="erp_write:2:confirmed_date",
        prompt="Ngày XN giao hàng mới của dòng 2",
        fields=[
            ChatDateField(
                kind="date",
                name="confirmed_date",
                label="Ngày XN giao hàng",
                value=date(2026, 12, 5),
            ),
            ChatQuantityField(
                kind="quantity",
                name="quantity",
                label="Số lượng",
                unit="PCS",
                decimals=4,
                value="1200",
            ),
            ChatTextField(kind="text", name="reason", label="Lý do hủy", max_length=192),
        ],
        subject_version=6,
        submit_label="Gửi đề xuất",
    ),
    ChatFileBlock(
        type="file",
        file_id=uuid.UUID(int=23),
        name="Bản vẽ NRV-01.pdf",
        size_bytes=48_213,
        state="refused",
        reason="Trình quét phát hiện mã độc trong tệp",
    ),
)
FORM = EVERY[-2]
assert isinstance(FORM, ChatFormBlock)


@pytest.mark.parametrize("turn", [EVERY[:BLOCKS_PER_TURN], EVERY[BLOCKS_PER_TURN:]])
def test_every_block_round_trips_through_a_store(turn: tuple[ChatBlock, ...]) -> None:
    stored = blocks_stored(turn)

    assert stored is not None
    # What a jsonb column keeps, and reads back the same.
    assert blocks_from_stored(json.loads(json.dumps(stored))) == turn


def test_none_is_stored_as_nothing_and_an_old_row_reads_as_none() -> None:
    assert blocks_stored(()) is None
    assert blocks_from_stored(None) == ()


@pytest.mark.parametrize(
    "block",
    [
        {"type": "form", "fields": []},
        {
            "type": "form",
            "subject": "x",
            "prompt": "x",
            "subject_version": 1,
            "submit_label": "Gửi",
            "fields": [{"kind": "time", "name": "at", "label": "Giờ"}],
        },
        {"type": "file", "name": "x"},
        {
            "type": "file",
            "file_id": str(uuid.UUID(int=1)),
            "name": "a.pdf",
            "size_bytes": 1,
            "state": "opened",
        },
        {"type": "decision", "statement": "x"},
        {"prompt": "no type", "options": [{"label": "a", "value": "a"}]},
    ],
)
def test_a_type_the_union_does_not_hold_is_refused(block: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        CHAT_BLOCKS.validate_python([block])


def test_a_choice_offers_each_value_once_and_knows_what_it_offered() -> None:
    choice = EVERY[2]
    assert isinstance(choice, ChatChoiceBlock)

    assert choice.offers("9a7e")
    assert not choice.offers("ffff")
    with pytest.raises(ValidationError, match="value of its own"):
        ChatChoiceBlock(
            type="choice",
            prompt="Chọn",
            options=[
                ChatChoiceOption(label="A", value="1"),
                ChatChoiceOption(label="B", value="1"),
            ],
        )


def test_a_choice_has_an_option_and_a_bounded_number_of_them() -> None:
    with pytest.raises(ValidationError):
        ChatChoiceBlock(type="choice", prompt="Chọn", options=[])
    many = [ChatChoiceOption(label=f"P{i}", value=str(i)) for i in range(CHOICE_OPTIONS + 1)]
    with pytest.raises(ValidationError):
        ChatChoiceBlock(type="choice", prompt="Chọn", options=many)


@pytest.mark.parametrize("value", ["có dấu", "a b", "<script>", ""])
def test_an_option_value_is_a_plain_code(value: str) -> None:
    with pytest.raises(ValidationError):
        ChatChoiceOption(label="A", value=value)


@pytest.mark.parametrize(
    "link", ["//evil.example", "/\\evil.example", "https://evil.example", "javascript:x", "/a b"]
)
def test_a_card_links_only_to_a_page_of_this_app(link: str) -> None:
    with pytest.raises(ValidationError):
        ChatCardBlock(type="card", title="x", fields=[], link=link)


def test_a_confirm_carries_a_full_hash() -> None:
    with pytest.raises(ValidationError):
        ChatConfirmBlock(
            type="confirm", statement="x", subject_version=1, content_hash="ab12", label="OK"
        )


def test_a_line_filled_in_at_run_time_shortens_to_fit_a_button() -> None:
    assert as_line("Giao cho Hoàng Thị Diệu") == "Giao cho Hoàng Thị Diệu"
    long = "Giao cho " + "N" * 300
    fitted = as_line(long)
    assert len(fitted) == 200 and fitted.endswith("…") and long.startswith(fitted[:-1])
    assert as_line("x" * 200) == "x" * 200
    # What it returns is a line every block takes.
    ChatChoiceOption(label=fitted, value="a")


def test_a_table_row_has_one_cell_per_column() -> None:
    with pytest.raises(ValidationError, match="one cell per column"):
        ChatTableBlock(type="table", columns=["A", "B"], rows=[["1"]])


def test_the_exported_schema_is_the_one_this_module_holds() -> None:
    # `scripts/generate_contracts.py` writes it; the frame's test reads it.
    exported = json.loads((REPO / "contracts" / "jsonschema" / "chat_blocks.json").read_text())

    assert exported == json.loads(json.dumps(chat_blocks_schema()))


@pytest.mark.parametrize(
    "approval_type", ["", "Sales.quote", "sales quote", "sales/quote", "1sales"]
)
def test_a_decision_names_its_approval_type_as_a_plain_code(approval_type: str) -> None:
    with pytest.raises(ValidationError):
        ChatDecisionBlock(
            type="decision",
            approval_id=uuid.UUID(int=7),
            approval_type=approval_type,
            statement="x",
            requires_comment=False,
            approve_label="Duyệt",
            return_label="Trả lại",
        )


def test_a_decision_names_a_real_version_or_none() -> None:
    fields: dict[str, object] = {
        "type": "decision",
        "approval_id": str(uuid.UUID(int=7)),
        "approval_type": "erp_write.sales_order",
        "statement": "x",
        "requires_comment": False,
        "approve_label": "Duyệt",
        "return_label": "Trả lại",
    }
    assert ChatDecisionBlock.model_validate(fields).subject_version is None
    with pytest.raises(ValidationError):
        ChatDecisionBlock.model_validate({**fields, "subject_version": 0})


def test_a_form_reads_each_field_as_its_kind() -> None:
    read = FORM.read(
        {"confirmed_date": "2026-12-09", "quantity": "1250.5", "reason": "  Khách hủy  "}
    )

    assert read == {
        "confirmed_date": date(2026, 12, 9),
        "quantity": Decimal("1250.5"),
        "reason": "Khách hủy",
    }


@pytest.mark.parametrize(
    ("values", "field"),
    [
        # Each field filled in, and no other.
        ({"quantity": "1", "reason": "x"}, "confirmed_date"),
        ({"confirmed_date": "2026-12-09", "quantity": "1", "reason": "   "}, "reason"),
        ({"confirmed_date": "2026-12-09", "quantity": "1", "reason": "x", "price": "9"}, "price"),
        # A day, written one way only.
        ({"confirmed_date": "09/12/2026", "quantity": "1", "reason": "x"}, "confirmed_date"),
        ({"confirmed_date": "2026-02-30", "quantity": "1", "reason": "x"}, "confirmed_date"),
        # A quantity above zero, plain, within the field's decimals.
        ({"confirmed_date": "2026-12-09", "quantity": "0", "reason": "x"}, "quantity"),
        ({"confirmed_date": "2026-12-09", "quantity": "-3", "reason": "x"}, "quantity"),
        ({"confirmed_date": "2026-12-09", "quantity": "1.200,5", "reason": "x"}, "quantity"),
        ({"confirmed_date": "2026-12-09", "quantity": "1e3", "reason": "x"}, "quantity"),
        ({"confirmed_date": "2026-12-09", "quantity": "1.23456", "reason": "x"}, "quantity"),
        # A text within its length, counted as the browser counts it.
        ({"confirmed_date": "2026-12-09", "quantity": "1", "reason": "x" * 193}, "reason"),
        ({"confirmed_date": "2026-12-09", "quantity": "1", "reason": "\U00020000" * 97}, "reason"),
    ],
)
def test_a_form_refuses_a_value_naming_its_field(values: dict[str, str], field: str) -> None:
    with pytest.raises(DomainError) as refused:
        FORM.read(values)

    assert refused.value.details == {"field": field, "rule": "form_value"}


def test_a_form_takes_trailing_zeros_within_its_decimals() -> None:
    read = FORM.read({"confirmed_date": "2026-12-09", "quantity": "12.50000", "reason": "x"})

    assert read["quantity"] == Decimal("12.5")


def test_a_form_has_a_field_and_names_each_once() -> None:
    with pytest.raises(ValidationError):
        ChatFormBlock(
            type="form", subject="x", prompt="x", fields=[], subject_version=1, submit_label="Gửi"
        )
    twice = ChatTextField(kind="text", name="reason", label="Lý do", max_length=10)
    with pytest.raises(ValidationError, match="name of its own"):
        ChatFormBlock(
            type="form",
            subject="x",
            prompt="x",
            fields=[twice, twice],
            subject_version=1,
            submit_label="Gửi",
        )


@pytest.mark.parametrize("name", ["", "Reason", "lý_do", "a b", "1st"])
def test_a_field_name_is_a_plain_code(name: str) -> None:
    with pytest.raises(ValidationError):
        ChatTextField(kind="text", name=name, label="x", max_length=10)


@pytest.mark.parametrize(
    ("state", "reason", "ok"),
    [
        ("scanning", None, True),
        ("ready", None, True),
        ("refused", "Tệp có mật khẩu", True),
        ("refused", None, False),
        ("ready", "Tệp có mật khẩu", False),
    ],
)
def test_a_file_says_why_only_when_refused(state: str, reason: str | None, ok: bool) -> None:
    block = {
        "type": "file",
        "file_id": str(uuid.UUID(int=1)),
        "name": "a.pdf",
        "size_bytes": 10,
        "state": state,
        "reason": reason,
    }
    if ok:
        assert CHAT_BLOCKS.validate_python([block])[0].type == "file"
    else:
        with pytest.raises(ValidationError):
            CHAT_BLOCKS.validate_python([block])
