"""Typed messages a worker's chat sends under an answer,
in place of a free control: the one schema every context's chat uses, and
the one the shared chat frame (`@dw/ui`'s `AssistantChat`) draws.

- **`card`**: a record named in a few label/value lines, and a link to its
  page inside the app.
- **`confirm`**: a statement the person confirms, bound to the subject's
  version and the statement's content hash; the context's own route checks
  both again before anything happens.
- **`choice`**: one pick among options code found (the people a case may be
  given to, say). Each option's ``value`` is opaque to the browser and made
  by code, never a model's id; the context refuses a value it did not offer.
- **`table`**: columns and rows of text.
- **`decision`**: a pending approval the person may
  decide now, in words, with "approve" and "return". A press goes to the
  platform's decide (`POST /api/v1/approvals/{id}/decisions`) with the
  subject's version the block was made at, where every check of a decision
  runs again; the block is offered only to someone those checks would let
  decide it (`approval_deciders.offered_to`).
- **`form`**: a few typed values the person fills in (a
  calendar day, a quantity in a unit, a short text) in place of saying them
  in words, bound to the subject's version. `ChatFormBlock.read` checks a
  submission against the block as it was kept, field by field, before the
  context's own rule (the one its page's route runs) decides the values.

- **`file`**: a file the person attached in the chat,
  its name, size and where it stands (`scanning`, `ready`, `refused` with
  the reason in words). It carries no link: its bytes come from the
  context's own route by ``file_id``, which checks the reader's access again
  and hands over only a ``ready`` file.
- **`step`**: a step of a case that takes
  one press, offered as a card in the case's conversation when it became
  the person's next one. It names the step in the context's own code and
  whether it is still open, as the context reads the subject now; the app's
  registry of steps draws it, and its press calls the very route the
  context's page calls, which checks scope and state again.

A block says what to show and what a press sends back; the frame starts
nothing itself, and the route a press reaches is the context's (the
platform's, for a decision). Every string is text, never markup. A type the
union does not hold is refused wherever a block is read.

Exported as `contracts/jsonschema/chat_blocks.json`
(`scripts/generate_contracts.py`), which the frame's test reads.
"""

from __future__ import annotations

import re
import uuid
from collections.abc import Mapping
from datetime import date
from decimal import Decimal
from typing import Annotated, Final, Literal

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, model_validator

from dw_kernel.errors import DomainError

_FROZEN = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)

# A short line: a label, a title, a button, an option.
_LINE: Final = 200
# A sentence or a cell: as long as an answer a turn keeps.
_TEXT: Final = 4000
# The most options one choice offers; a context with more says them in words.
CHOICE_OPTIONS: Final = 30
_FIELDS: Final = 20
_COLUMNS: Final = 12
_ROWS: Final = 200

# An option's value, as a choice sends it and a route takes it back.
OPTION_VALUE: Final = r"^[A-Za-z0-9_.:-]{1,100}$"

Line = Annotated[str, Field(min_length=1, max_length=_LINE)]
Text = Annotated[str, Field(min_length=1, max_length=_TEXT)]
Cell = Annotated[str, Field(max_length=_TEXT)]


def as_line(text: str) -> str:
    """``text`` as a short line: a label filled in at run time (a tenant's
    wording around a person's name) cut to the line's length with an
    ellipsis, so a long name shortens a button rather than failing the read."""
    return text if len(text) <= _LINE else text[: _LINE - 1] + "…"


class ChatCardField(BaseModel):
    model_config = _FROZEN

    label: Line
    value: Text


class ChatCardBlock(BaseModel):
    """A record in a few lines, and its page."""

    model_config = _FROZEN

    type: Literal["card"]
    title: Line
    fields: list[ChatCardField] = Field(max_length=_FIELDS)
    # A page of this app, by its path: never another origin, so a block
    # cannot send a person off the product.
    link: Annotated[str, Field(pattern=r"^/([^/\\\s][^\s]{0,499})?$")] | None = None


class ChatConfirmBlock(BaseModel):
    """A statement the person confirms, bound to what they were shown."""

    model_config = _FROZEN

    type: Literal["confirm"]
    statement: Text
    # The subject's version when the statement was made; the context refuses
    # a confirmation once the subject has moved on.
    subject_version: Annotated[int, Field(ge=0)]
    content_hash: Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
    label: Line


class ChatChoiceOption(BaseModel):
    model_config = _FROZEN

    label: Line
    # Made by code, sent back as it is: the browser never reads into it.
    value: Annotated[str, Field(pattern=OPTION_VALUE)]


class ChatChoiceBlock(BaseModel):
    """One pick among options code found."""

    model_config = _FROZEN

    type: Literal["choice"]
    prompt: Line
    options: list[ChatChoiceOption] = Field(min_length=1, max_length=CHOICE_OPTIONS)

    @model_validator(mode="after")
    def _distinct(self) -> ChatChoiceBlock:
        values = [option.value for option in self.options]
        if len(set(values)) != len(values):
            raise ValueError("each option of a choice sends a value of its own")
        return self

    def offers(self, value: str) -> bool:
        """Whether ``value`` is one this choice offered."""
        return any(option.value == value for option in self.options)


class ChatTableBlock(BaseModel):
    """Columns and rows of text."""

    model_config = _FROZEN

    type: Literal["table"]
    columns: list[Line] = Field(min_length=1, max_length=_COLUMNS)
    rows: list[list[Cell]] = Field(max_length=_ROWS)

    @model_validator(mode="after")
    def _rectangular(self) -> ChatTableBlock:
        if any(len(row) != len(self.columns) for row in self.rows):
            raise ValueError("every row of a table has one cell per column")
        return self


class ChatDecisionBlock(BaseModel):
    """A pending approval the person may decide now, said in words."""

    model_config = _FROZEN

    type: Literal["decision"]
    approval_id: uuid.UUID
    # Which web client decides it (`approvalClient`), as the approval names
    # its type; never shown as words.
    approval_type: Annotated[str, Field(pattern=r"^[a-z][a-z0-9_.]{0,99}$")]
    statement: Text
    # The subject's version the statement was made at, sent with the
    # decision; the type's guard refuses it once the subject has moved on.
    # None for a type whose guard reads no version.
    subject_version: Annotated[int, Field(ge=1)] | None = None
    # Whether the decision needs a written comment (a strict type, which
    # `decide` refuses without one); a return always asks for its reason.
    requires_comment: bool
    approve_label: Line
    return_label: Line


# A form field's name: what the context reads its value by, and what a
# refusal names.
FIELD_NAME: Final = r"^[a-z][a-z0-9_]{0,39}$"
FORM_FIELDS: Final = 5
# The most decimals a quantity field takes.
_DECIMALS: Final = 6
# A quantity as the frame sends it and a field states it: plain digits, a
# point, no grouping and no sign (the frame reads the Vietnamese comma).
_QUANTITY: Final = re.compile(r"^\d{1,14}(\.\d{1,6})?$")
_DAY: Final = re.compile(r"^\d{4}-\d{2}-\d{2}$")

FieldName = Annotated[str, Field(pattern=FIELD_NAME)]
PlainQuantity = Annotated[str, Field(pattern=_QUANTITY.pattern)]


def units(text: str) -> int:
    """``text``'s length as a browser's ``maxLength`` counts it (UTF-16 code
    units): a character outside the BMP is two."""
    return len(text.encode("utf-16-le")) // 2


class ChatDateField(BaseModel):
    """A calendar day, sent as ``YYYY-MM-DD``; ``value`` is the one it holds now."""

    model_config = _FROZEN

    kind: Literal["date"]
    name: FieldName
    label: Line
    value: date | None = None


class ChatQuantityField(BaseModel):
    """A quantity in ``unit``, above zero, with at most ``decimals`` decimals."""

    model_config = _FROZEN

    kind: Literal["quantity"]
    name: FieldName
    label: Line
    unit: Annotated[str, Field(min_length=1, max_length=20)]
    decimals: Annotated[int, Field(ge=0, le=_DECIMALS)]
    value: PlainQuantity | None = None


class ChatTextField(BaseModel):
    """A short text of at most ``max_length`` (UTF-16 units, as the browser
    counts them)."""

    model_config = _FROZEN

    kind: Literal["text"]
    name: FieldName
    label: Line
    max_length: Annotated[int, Field(ge=1, le=_TEXT)]
    value: Text | None = None


ChatFormField = Annotated[
    ChatDateField | ChatQuantityField | ChatTextField, Field(discriminator="kind")
]
FormValue = date | Decimal | str


def _refused(field: ChatDateField | ChatQuantityField | ChatTextField, why: str) -> DomainError:
    return DomainError(f"{field.label}: {why}", details={"field": field.name, "rule": "form_value"})


class ChatFormBlock(BaseModel):
    """A few typed values to fill in, bound to the subject's version."""

    model_config = _FROZEN

    type: Literal["form"]
    # What the form fills in, in the context's own code (an order line's
    # field, say): kept with the block, read by the context from its own
    # copy, and never taken back from a submission. Not shown.
    subject: Annotated[str, Field(pattern=OPTION_VALUE)]
    prompt: Line
    fields: list[ChatFormField] = Field(min_length=1, max_length=FORM_FIELDS)
    # The subject's version the form was made at; the context refuses a
    # submission once the subject has moved on.
    subject_version: Annotated[int, Field(ge=0)]
    submit_label: Line

    @model_validator(mode="after")
    def _distinct(self) -> ChatFormBlock:
        names = [field.name for field in self.fields]
        if len(set(names)) != len(names):
            raise ValueError("each field of a form has a name of its own")
        return self

    def read(self, values: Mapping[str, str]) -> dict[str, FormValue]:
        """``values`` as this form's fields type them, every field filled in
        and no other: a day, a quantity, a text. A value that is not one is
        refused naming its field (`DomainError`, ``details.field``); the
        context's own rule then decides what the values may be."""
        stray = sorted(set(values) - {field.name for field in self.fields})
        if stray:
            raise DomainError(
                "the form has no such field", details={"field": stray[0], "rule": "form_value"}
            )
        read: dict[str, FormValue] = {}
        for field in self.fields:
            text = values.get(field.name, "").strip()
            if not text:
                raise _refused(field, "chưa điền")
            match field:
                case ChatDateField():
                    try:
                        if not _DAY.match(text):
                            raise ValueError(text)
                        read[field.name] = date.fromisoformat(text)
                    except ValueError:
                        raise _refused(field, "không phải một ngày") from None
                case ChatQuantityField():
                    if not _QUANTITY.match(text) or Decimal(text) <= 0:
                        raise _refused(field, "phải là số lớn hơn 0")
                    if len(text.partition(".")[2].rstrip("0")) > field.decimals:
                        raise _refused(field, f"tối đa {field.decimals} chữ số thập phân")
                    read[field.name] = Decimal(text)
                case ChatTextField():
                    if units(text) > field.max_length:
                        raise _refused(field, f"dài quá {field.max_length} ký tự")
                    read[field.name] = text
        return read


# Where an attached file stands: being scanned and read,
# ready (scanned clean and read), or refused with its reason. A context's
# table holds the same set by a CHECK.
ChatFileState = Literal["scanning", "ready", "refused"]


class ChatFileBlock(BaseModel):
    """A file attached in the chat, and where it stands."""

    model_config = _FROZEN

    type: Literal["file"]
    # What the context's own route fetches the bytes by; never a path.
    file_id: uuid.UUID
    name: Line
    size_bytes: Annotated[int, Field(ge=1)]
    state: ChatFileState
    # Why a refused file was, in words; only on one.
    reason: Line | None = None

    @model_validator(mode="after")
    def _reason_of_refusal(self) -> ChatFileBlock:
        if (self.state == "refused") != (self.reason is not None):
            raise ValueError("a refused file says why, and only a refused one")
        return self


# Whether a step is still the person's to take, as the context reads its
# subject now; "done" also covers a step no longer needed.
ChatStepState = Literal["open", "done"]


class ChatStepBlock(BaseModel):
    """A step that takes one press, offered as a card."""

    model_config = _FROZEN

    type: Literal["step"]
    # Which step, in the context's own code: the app's registry of steps
    # draws it and presses it; never shown as words.
    step: Annotated[str, Field(pattern=r"^[a-z][a-z0-9_]{0,39}(\.[a-z0-9_]{1,40}){0,2}$")]
    state: ChatStepState
    # The subject's version now, which a press sends as the page's own
    # button does; the route refuses it once the subject has moved on.
    subject_version: Annotated[int, Field(ge=1)]


ChatBlock = Annotated[
    ChatCardBlock
    | ChatConfirmBlock
    | ChatChoiceBlock
    | ChatTableBlock
    | ChatDecisionBlock
    | ChatFormBlock
    | ChatFileBlock
    | ChatStepBlock,
    Field(discriminator="type"),
]
# The most blocks one answer carries.
BLOCKS_PER_TURN: Final = 5

ChatBlocks = Annotated[list[ChatBlock], Field(max_length=BLOCKS_PER_TURN)]
CHAT_BLOCKS: Final[TypeAdapter[list[ChatBlock]]] = TypeAdapter(ChatBlocks)


def blocks_from_stored(stored: object) -> tuple[ChatBlock, ...]:
    """Blocks as a store kept them (`CHAT_BLOCKS` dumped as JSON); None or an
    empty list is none. A type this schema does not hold is refused."""
    if stored is None:
        return ()
    return tuple(CHAT_BLOCKS.validate_python(stored))


def blocks_stored(blocks: tuple[ChatBlock, ...]) -> list[dict[str, object]] | None:
    """``blocks`` as a store keeps them; None for none."""
    return CHAT_BLOCKS.dump_python(list(blocks), mode="json") if blocks else None


def chat_blocks_schema() -> dict[str, object]:
    """The JSON Schema of a turn's blocks, as `chat_blocks.json` holds it."""
    return CHAT_BLOCKS.json_schema(ref_template="#/$defs/{model}")
