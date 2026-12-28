"""A person's signature on the mail a DW sends from their mailbox.

- **Plain text only.** What a person types is never markup: the job escapes
  the whole body, the signature with it (`outbox_folder.flow_job`), so a
  ``<script>`` in a signature arrives as text.
- **One way it is appended** (`signed`): after the body, below the usual
  ``-- `` line. The web's preview shows the same text by appending what the
  API calls ``appended`` (`appended`), never a separator of its own.
- **No signature, no separator:** a body with none goes as it was written.
"""

from __future__ import annotations

import re
from typing import Final

# The table's CHECK says the same (`char_length`, migration 5369245b35bd).
SIGNATURE_MAX: Final = 1000
# What stands between the body and the signature: a blank line, then the
# conventional signature line "-- ".
SEPARATOR: Final = "\n\n-- \n"
# Control characters other than a line break or a tab: nothing a person types
# into a signature, and PostgreSQL refuses a NUL in text outright.
_CONTROL: Final = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")


def signature_text(raw: str) -> str | None:
    """The signature as stored: line breaks as ``\\n``, outer blank space
    trimmed; None when nothing is left (no signature). Refuses one longer
    than `SIGNATURE_MAX` or holding a control character."""
    text = raw.replace("\r\n", "\n").replace("\r", "\n").strip()
    if not text:
        return None
    if len(text) > SIGNATURE_MAX:
        raise ValueError(f"a signature is at most {SIGNATURE_MAX} characters")
    if _CONTROL.search(text):
        raise ValueError("a signature holds no control characters")
    return text


def appended(signature: str | None) -> str:
    """What follows the body when ``signature`` is the sender's: the
    separator and the signature, or nothing."""
    return f"{SEPARATOR}{signature}" if signature else ""


def signed(body: str, signature: str | None) -> str:
    """The body as it goes, the sender's signature appended."""
    return f"{body}{appended(signature)}"
