"""How far a run has come. Each part of the run gives it to the next one.

It travels through Redis as JSON. So it holds only numbers, the name of a table
and the id of a row, never a path or a content.
"""

from dataclasses import asdict, dataclass, replace
from typing import Any, Self
from uuid import UUID


@dataclass(frozen=True, kw_only=True)
class StepResult:
    """What one small piece of work has done.

    Attributes:
        last_id: The last row it has looked at, old or new. `None` when no row
            was left, so the step is finished. A window without any old value
            does not finish it.
        changed_count: Values and files that have the current key now.
        still_old_count: Readable ones that still have another key.
        unreadable_count: Ones that no key can open, or whose file is missing.
    """

    last_id: UUID | None = None
    changed_count: int = 0
    still_old_count: int = 0
    unreadable_count: int = 0


@dataclass(frozen=True, kw_only=True)
class RotationProgress:
    """The place of a run and its numbers so far.

    Attributes:
        key_version: The version that was current at the start of the run. The
            numbers are true only for this version.
        step_name: The step that comes next. `None` when the run is finished.
        after_id: The last finished row of this step.
        changed_count: See `StepResult`.
        still_old_count: See `StepResult`. Only the last count sets it.
        unreadable_count: See `StepResult`. Only the last count sets it.
    """

    key_version: int
    step_name: str | None
    after_id: UUID | None = None
    changed_count: int = 0
    still_old_count: int = 0
    unreadable_count: int = 0

    @property
    def can_old_key_be_removed(self) -> bool:
        """Whether nothing is left that needs another key."""
        return (
            self.step_name is None
            and self.still_old_count == 0
            and self.unreadable_count == 0
        )

    def add(self, result: StepResult) -> Self:
        """Add the numbers of one piece of work and go on behind its last row.

        Args:
            result: What was done.

        Returns:
            The new progress in the same step.
        """
        return replace(
            self,
            after_id=result.last_id,
            changed_count=self.changed_count + result.changed_count,
            still_old_count=self.still_old_count + result.still_old_count,
            unreadable_count=self.unreadable_count + result.unreadable_count,
        )

    def go_to(self, step_name: str | None) -> Self:
        """Start another step at its first row.

        Args:
            step_name: The step, or `None` after the last one.

        Returns:
            The new progress with the same numbers.
        """
        return replace(self, step_name=step_name, after_id=None)

    def to_message(self) -> dict[str, Any]:
        """Build the form for the message of the next part.

        Returns:
            Only values that JSON can hold.
        """
        after_id = None if self.after_id is None else str(self.after_id)
        return asdict(self) | {"after_id": after_id}

    @classmethod
    def from_message(cls, message: dict[str, Any]) -> Self:
        """Read the form of `to_message`.

        Args:
            message: The values.

        Returns:
            The progress.
        """
        values = dict(message)
        if values["after_id"] is not None:
            values["after_id"] = UUID(values["after_id"])
        return cls(**values)
