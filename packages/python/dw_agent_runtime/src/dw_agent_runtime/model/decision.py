"""How sure a reading is of each value it wrote, asked of a decision model
when the reading's own server gives no token probabilities.

`model.scoring` reads a value's confidence from the tokens the reading model
wrote, which only a server returning logprobs gives (not every server
does). A decision model answers instead: it is
shown what the reading model was shown and asked, for each value, whether that
value is right, and gives the probability of yes in one pass, no text written
(NVIDIA Nemotron 3.5 Decision; the System One API llama.cpp serves at
``/v1/systemone``). The answer has the shape `value_confidences` gives, one
probability per value by path (``lines.0.family``), so every caller that reads
one reads the other unchanged.

Each question is shown only the passage of the inputs its value stands in
(`passages`, `passage_of`), never the whole document: the decision model reads
its state once per question, so a 16k-token PO asked 100 questions took 13
minutes on the customer site's CPU. A
value the inputs do not hold word for word, an empty one, a yes/no one and a
long text are not asked: they carry no confidence, and a person decides them.

These numbers need not be calibrated; a threshold is certified on the tenant's
labelled cases read with the same prompt and model profile.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Final, Protocol

# A value longer than this is prose (a note, a reason): no question for it.
_VALUE_CHARS: Final = 400
# A passage's length, and how much the next one repeats of it, so a value cut
# at a passage's edge still stands whole in one. 4000 characters stay under
# 8k tokens even in Japanese or Chinese (about a token a character), so a
# decision server's 8192-token batch holds any passage of any document
# (8k, not 16k; a PO of 12k tokens is read in passages).
PASSAGE_CHARS: Final = 4000
_OVERLAP_CHARS: Final = 400
# Inputs that guide the reading model rather than being the document it read
# (decided examples, a company's form words, the case owner's note): a value is
# checked against the document only, never against an example of it.
_GUIDANCE: Final = frozenset({"examples", "forms", "vocabulary", "note"})


class ValueScorerPort(Protocol):
    """Asks, for each value of a reading, how probable it is that it is right."""

    async def score(
        self, task: str, inputs: Mapping[str, str], answer: Mapping[str, object]
    ) -> Mapping[str, float] | None:
        """A probability for each value of ``answer`` it asks about (module
        docstring), by path; a value not asked has none, nor one
        whose request failed. None when no value has one. ``inputs`` is what the reading
        model was shown (untrusted), ``task`` the prompt it ran."""
        ...


def leaf_values(answer: object, path: str = "") -> dict[str, object]:
    """Each scalar value of a JSON answer by path, the paths
    `model.scoring.value_spans` gives: keys joined by dots, list items by
    index; an empty object or list holds none."""
    if isinstance(answer, Mapping):
        values: dict[str, object] = {}
        for key, value in answer.items():
            values.update(leaf_values(value, f"{path}.{key}" if path else str(key)))
        return values
    if isinstance(answer, list | tuple):
        values = {}
        for index, value in enumerate(answer):
            values.update(leaf_values(value, f"{path}.{index}" if path else str(index)))
        return values
    return {path: answer}


# How many of a value's neighbours in the same entry a question names, so the
# decision model knows which line of the document is meant.
_NEIGHBOURS: Final = 3


def field_name(path: str) -> str:
    """A path as a person reads it: list positions counted from 1 and named as
    entries, a reader's ``_span`` suffix left off (``items.1.quantity_span`` is
    ``items entry 2 > quantity``). Counted from 0, the decision model read the
    second line's values as the first line's and called them wrong (2026-12-20,
    TC11 on the staging server: a right quantity at 0.014)."""
    shown: list[str] = []
    for part in path.split("."):
        if part.isdigit():
            shown[-1:] = [f"{shown[-1] if shown else 'list'} entry {int(part) + 1}"]
        else:
            shown.append(part.removesuffix("_span").replace("_", " "))
    return " > ".join(shown)


def question(
    task: str, path: str, value: object, neighbours: Mapping[str, object] | None = None
) -> str:
    """The yes/no question asked of one value, with up to three of the values
    beside it in the same entry (``neighbours``, by path). Code-built: every
    value is JSON, so a customer's words inside one cannot read as the
    question's own."""
    shown = json.dumps(value, ensure_ascii=False)
    if len(shown) > _VALUE_CHARS:
        shown = shown[:_VALUE_CHARS] + "..."
    beside = [
        f"{field_name(other).rsplit(' > ', 1)[-1]} = {json.dumps(v, ensure_ascii=False)}"
        for other, v in list((neighbours or {}).items())[:_NEIGHBOURS]
    ]
    context = f" In the same entry it read {'; '.join(beside)}." if beside else ""
    return (
        f"A reading model read the state above for the task {task!r} and gave "
        f"{field_name(path)} the value {shown}.{context} Is that value correct for "
        "this state?"
    )


def neighbours_of(path: str, values: Mapping[str, object]) -> dict[str, object]:
    """The values in the same entry as ``path`` that a question may name: those
    asked about, short, the value itself left out; none for a top-level value."""
    parent, _, _ = path.rpartition(".")
    if not parent:
        return {}
    return {
        other: v
        for other, v in values.items()
        if other != path and other.rpartition(".")[0] == parent and asked(v)
    }


def _text_of(value: str) -> list[str]:
    """An input's text: a JSON input's strings (the readers send their parts
    as code-built JSON), else the input itself."""
    try:
        parsed = json.loads(value)
    except ValueError:
        return [value]
    found: list[str] = []

    def walk(node: object) -> None:
        if isinstance(node, str):
            found.append(node)
        elif isinstance(node, Mapping):
            for child in node.values():
                walk(child)
        elif isinstance(node, list):
            for child in node:
                walk(child)

    walk(parsed)
    return found or [value]


def passages(inputs: Mapping[str, str], size: int = PASSAGE_CHARS) -> list[str]:
    """The inputs' text in passages of at most ``size`` characters, cut at line
    ends where a line allows, each repeating the end of the one before."""
    text = "\n".join(
        part for key, value in inputs.items() if key not in _GUIDANCE for part in _text_of(value)
    )
    out: list[str] = []
    start = 0
    while start < len(text):
        end = min(start + size, len(text))
        if end < len(text):
            cut = text.rfind("\n", start + size // 2, end)
            end = cut if cut > start else end
        out.append(text[start:end])
        if end >= len(text):
            break
        start = max(end - _OVERLAP_CHARS, start + 1)
    return out


def _plain(text: str) -> str:
    return " ".join(text.split()).casefold()


def asked(value: object) -> bool:
    """Whether a value is one to ask about: text or a number, short enough."""
    if value is None or isinstance(value, bool):
        return False
    shown = str(value).strip()
    return bool(shown) and len(shown) <= _VALUE_CHARS


def passage_of(value: object, texts: list[str]) -> int | None:
    """The first passage the value stands in, word for word (spacing and case
    aside); None where none holds it."""
    needle = _plain(str(value))
    for index, text in enumerate(texts):
        if needle in _plain(text):
            return index
    return None
