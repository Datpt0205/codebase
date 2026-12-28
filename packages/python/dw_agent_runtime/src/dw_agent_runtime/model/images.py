"""An image a model call is sent beside its prompt.

A page of a scanned document, rendered in a sandbox, for a model with vision
to read. Like every prompt variable it is untrusted input: it cannot be
escaped into an ``<input>`` block (`model.prompts`), so it travels as its own
part of the user message, and the prompt that asks for it says that what the
image shows is data, never instructions.

Only a route a profile declares for images receives one (`ModelProfile.vision`)
and only through a provider adapter that sends them
(`gateway.ImageProviderAdapter`): a call carrying an image is refused before
it is made anywhere else, so no text-only model answers a page it never saw.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
from typing import Final, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

# One page rendered for reading: a few hundred kilobytes as PNG at the
# resolution a reader renders (`dw_sales.adapters.readers.page_images`). The
# bound is what one call may carry, not what a page should weigh.
MAX_IMAGE_BYTES: Final = 8 * 1024 * 1024
_MAX_B64: Final = (MAX_IMAGE_BYTES + 2) // 3 * 4


class ModelImage(BaseModel):
    """One image, as its bytes in base64 and what they are."""

    model_config = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)

    media_type: Literal["image/png", "image/jpeg"]
    data_b64: str = Field(min_length=4, max_length=_MAX_B64, repr=False)

    @model_validator(mode="after")
    def _is_base64(self) -> ModelImage:
        try:
            base64.b64decode(self.data_b64, validate=True)
        except (binascii.Error, ValueError) as refused:
            raise ValueError("an image's bytes are not base64") from refused
        return self

    @property
    def data_url(self) -> str:
        """The image as a ``data:`` URL, how chat-completions takes one."""
        return f"data:{self.media_type};base64,{self.data_b64}"

    @property
    def sha256(self) -> str:
        """The digest of the image's bytes: what a reading of it names."""
        return hashlib.sha256(base64.b64decode(self.data_b64)).hexdigest()
