"""The one-time setup code that makes the first Platform Operator.

Printed on the host by ``scripts/setup_code.py`` and typed on the portal's
"Thiết lập lần đầu" screen. Twelve symbols from 31 that no one misreads (no
0/O, 1/I/L), shown as ``XXXX-XXXX-XXXX``: 31**12 is about 2**59.4, so guessing
it online, one HTTP request per try, is moot without a rate limit. Only the
SHA-256 of the normalised code is stored; a person may type it in lower case,
with or without the dashes or spaces.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets

ALPHABET = "23456789ABCDEFGHJKMNPQRSTUVWXYZ"
LENGTH = 12
_GROUP = 4


def new_setup_code() -> str:
    """A fresh code, grouped for reading: ``XXXX-XXXX-XXXX``."""
    raw = "".join(secrets.choice(ALPHABET) for _ in range(LENGTH))
    return "-".join(raw[i : i + _GROUP] for i in range(0, LENGTH, _GROUP))


def normalise(typed: str) -> str:
    """What was typed, upper-cased, without spaces or dashes."""
    return "".join(ch for ch in typed.upper() if not ch.isspace() and ch != "-")


def setup_code_hash(code: str) -> str:
    """The stored form: SHA-256 hex of the normalised code."""
    return hashlib.sha256(normalise(code).encode("utf-8")).hexdigest()


def setup_code_matches(typed: str, stored_hash: str) -> bool:
    """Whether ``typed`` is the code whose hash is stored, in constant time."""
    return hmac.compare_digest(setup_code_hash(typed), stored_hash)
