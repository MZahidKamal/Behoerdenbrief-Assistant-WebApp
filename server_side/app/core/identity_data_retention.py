"""How long the identity data of a deleted account stays (PRD H-05).

The email, the name and the date of birth stay for a while after the deletion
(SECURITY §16.4, MEMORY D-381). Invoices have a legal period that starts at the
end of their year, so with an invoice the data stays much longer.

The numbers are here and not in the feature `users`, because the API and a
developer command both take them from the settings.
"""

from dataclasses import dataclass
from datetime import date, datetime, timedelta

from app.core.config import Settings
from app.core.date_and_time import get_berlin_calendar_day


@dataclass(frozen=True, kw_only=True)
class IdentityDataRetention:
    """The two periods. They count from calendar days in Europe/Berlin.

    Attributes:
        years_after_invoice: How many full years the data stays after the year
            of the newest invoice.
        days_after_deletion: How many days the data stays at least after the
            day of the deletion, with or without an invoice.
    """

    years_after_invoice: int
    days_after_deletion: int

    @classmethod
    def from_settings(cls, settings: Settings) -> IdentityDataRetention:
        """Take the numbers from the settings.

        Args:
            settings: The app settings.

        Returns:
            The two periods.
        """
        return cls(
            years_after_invoice=settings.identity_data_retention_years_after_invoice,
            days_after_deletion=settings.identity_data_retention_days_after_deletion,
        )

    def find_last_day(
        self, *, deleted_at: datetime, newest_invoice_issued_at: datetime | None
    ) -> date:
        """Find the last day on which the data stays. It may go the day after.

        Example with 8 years and 90 days: deleted on 2026-05-04, the last day is
        2026-08-02. With an invoice from March 2026 it is 2034-12-31.

        Args:
            deleted_at: The moment of the deletion.
            newest_invoice_issued_at: The date of the newest issued invoice, or
                `None` when the user never got one. A draft is not an invoice.

        Returns:
            The last day.

        Raises:
            ValueError: A moment has no time zone.
        """
        end_after_deletion = get_berlin_calendar_day(deleted_at) + timedelta(
            days=self.days_after_deletion
        )
        if newest_invoice_issued_at is None:
            return end_after_deletion

        # The legal period starts at the end of the year of the invoice.
        invoice_year = get_berlin_calendar_day(newest_invoice_issued_at).year
        end_after_invoice = date(invoice_year + self.years_after_invoice, 12, 31)
        return max(end_after_invoice, end_after_deletion)
