"""How much AI work one letter may use before its chats close (MEMORY D-346).

The unit is `input tokens + 5 x output tokens`, because an output token costs
about five times as much. It is only a rough measure for money: the models have
different prices.

The numbers are here and not in the feature `transactions`, because the API and
the worker both take them from the settings.
"""

from dataclasses import dataclass
from typing import Final

from app.core.config import Settings

# The price list for the EU has 1.65 USD for a million input tokens and 8.25 USD
# for a million output tokens (MEMORY D-339).
OUTPUT_TOKEN_UNITS: Final = 5


@dataclass(frozen=True, kw_only=True)
class LetterUsageLimit:
    """The limit of one letter. It never appears in an answer of the API.

    Attributes:
        max_units: From this number of units on, the chats are closed.
        assumed_units_per_unclear_call: What a model call counts at least when
            its counts are not complete. Nobody knows its real cost.
    """

    max_units: int
    assumed_units_per_unclear_call: int

    @classmethod
    def from_settings(cls, settings: Settings) -> LetterUsageLimit:
        """Take the numbers from the settings.

        Args:
            settings: The app settings.

        Returns:
            The limit.
        """
        return cls(
            max_units=settings.letter_usage_limit_units,
            assumed_units_per_unclear_call=(
                settings.letter_usage_assumed_units_per_unclear_call
            ),
        )
