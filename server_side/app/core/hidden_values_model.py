"""The base of every Pydantic model that holds text of a user or of an AI model."""

from collections.abc import Iterable
from typing import Any

from pydantic import BaseModel, ConfigDict


class HiddenValuesModel(BaseModel):
    """A model that never shows its values.

    A printed object can end up in a log line or in an error report. So `repr`
    shows only the class name, and an error of Pydantic does not repeat the
    input (SECURITY §15).
    """

    model_config = ConfigDict(frozen=True, hide_input_in_errors=True)

    # Without this, `repr` and `str` would print every value.
    def __repr_args__(self) -> Iterable[tuple[str | None, Any]]:
        """Give Pydantic no value to print.

        Returns:
            Nothing.
        """
        return ()
