"""Read and write the tables of the `cases` feature (DATA_MODEL §3.12)."""

from collections.abc import Collection, Sequence
from dataclasses import dataclass
from datetime import date
from uuid import UUID

from sqlalchemy import Select, delete, func, select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.ext.asyncio import AsyncSession

from app.features.cases.models import (
    CaseContactVersion,
    CaseReferenceNumber,
    LetterCase,
    UserAuthorityCase,
)
from app.features.letters.header_repository import (
    select_confirmation_times_of_user,
    select_uploaded_letters_of_user,
)


@dataclass(frozen=True, kw_only=True)
class CaseWithNewestDate:
    """One case with the date of its newest letter.

    Attributes:
        case: The case, still encrypted.
        newest_letter_date: The date, or `None` when no letter has one.
    """

    case: UserAuthorityCase
    newest_letter_date: date | None


async def lock_cases_of_user(database_session: AsyncSession, user_id: UUID) -> None:
    """Let all changes of the cases of one user run one after the other.

    The lock lasts until the caller's transaction ends. It comes after the lock
    of the letters and before every row of a case (MEMORY D-228).

    Args:
        database_session: The session that also changes the cases.
        user_id: The owner of the cases.
    """
    # Two users with the same hash would only wait for each other for a moment.
    lock_name = f"cases:{user_id}"
    await database_session.execute(
        select(func.pg_advisory_xact_lock(func.hashtextextended(lock_name, 0)))
    )


async def find_case_ids_by_hash(
    database_session: AsyncSession,
    *,
    user_id: UUID,
    authority_id: UUID,
    lookup_hashes: Collection[str],
) -> dict[str, UUID]:
    """Find the cases of a user at one authority by the hashes of their numbers.

    Args:
        database_session: The session that holds the lock of the cases.
        user_id: The owner of the cases.
        authority_id: The authority of the cases.
        lookup_hashes: The hashes of the numbers.

    Returns:
        The id of each found case, by its hash.
    """
    result = await database_session.execute(
        select(
            UserAuthorityCase.case_reference_lookup_hash, UserAuthorityCase.id
        ).where(
            UserAuthorityCase.user_id == user_id,
            UserAuthorityCase.authority_id == authority_id,
            UserAuthorityCase.case_reference_lookup_hash.in_(lookup_hashes),
        )
    )
    return {lookup_hash: case_id for lookup_hash, case_id in result}


async def list_linked_case_ids(
    database_session: AsyncSession, letter_id: UUID
) -> set[UUID]:
    """Read the cases that a letter is linked to.

    Args:
        database_session: The session that holds the lock of the cases.
        letter_id: The letter. The caller has checked its owner.

    Returns:
        The case ids.
    """
    case_ids = await database_session.scalars(
        select(LetterCase.case_id).where(LetterCase.letter_id == letter_id)
    )
    return set(case_ids)


async def add_letter_link(
    database_session: AsyncSession, *, letter_id: UUID, case_id: UUID, user_id: UUID
) -> None:
    """Link one letter to one case.

    Args:
        database_session: The session that holds the lock of the cases.
        letter_id: The letter. The caller has just saved it.
        case_id: The case. The caller has read it after the lock.
        user_id: The owner of both. The database refuses another one.
    """
    database_session.add(
        LetterCase(letter_id=letter_id, case_id=case_id, user_id=user_id)
    )
    await database_session.flush()


async def delete_history_of_letter(
    database_session: AsyncSession, letter_id: UUID, *, kept_case_ids: Collection[UUID]
) -> None:
    """Delete everything that one letter gave to the cases.

    The links to the kept cases stay, but their old numbers and contacts go.

    Args:
        database_session: The session that holds the lock of the cases.
        letter_id: The letter. The caller has checked its owner.
        kept_case_ids: The cases that the letter still belongs to.
    """
    for history_model in (CaseReferenceNumber, CaseContactVersion):
        await database_session.execute(
            delete(history_model)
            .where(history_model.source_letter_id == letter_id)
            .execution_options(synchronize_session=False)
        )
    await database_session.execute(
        delete(LetterCase)
        .where(
            LetterCase.letter_id == letter_id, LetterCase.case_id.not_in(kept_case_ids)
        )
        .execution_options(synchronize_session=False)
    )


async def delete_cases_without_uploaded_letter(
    database_session: AsyncSession, user_id: UUID
) -> None:
    """Delete the cases of a user that no uploaded letter supports any more.

    This must be a statement of its own after the lock of the cases. Then it
    sees every link that another transaction has saved before (READ COMMITTED).
    A composed letter keeps its versions and loses only its link.

    Args:
        database_session: The session that holds the lock of the cases.
        user_id: The owner of the cases.
    """
    uploaded_letters = select_uploaded_letters_of_user(user_id)
    supporting_link = (
        select(LetterCase.case_id)
        .join(uploaded_letters, uploaded_letters.c.letter_id == LetterCase.letter_id)
        .where(LetterCase.case_id == UserAuthorityCase.id)
        .correlate(UserAuthorityCase)
    )
    await database_session.execute(
        delete(UserAuthorityCase)
        .where(UserAuthorityCase.user_id == user_id, ~supporting_link.exists())
        .execution_options(synchronize_session=False)
    )


async def list_cases_of_user(
    database_session: AsyncSession, user_id: UUID, authority_id: UUID | None
) -> list[CaseWithNewestDate]:
    """Load the cases of a user, the case with the newest letter first.

    Args:
        database_session: The session of the caller.
        user_id: The owner of the cases.
        authority_id: Only cases at this authority. `None` gives all.

    Returns:
        The cases. A case without any letter date comes last. With the same
        date, the case with the newest confirmation comes first.
    """
    confirmation_times = select_confirmation_times_of_user(user_id)
    newest_rows = (
        select(
            CaseReferenceNumber.case_id,
            CaseReferenceNumber.source_letter_date,
            confirmation_times.c.confirmed_at,
        )
        .join(
            confirmation_times,
            confirmation_times.c.header_version_id
            == CaseReferenceNumber.source_header_version_id,
        )
        # The first row of each case.
        .ext(distinct_on(CaseReferenceNumber.case_id))
        .order_by(
            CaseReferenceNumber.case_id,
            CaseReferenceNumber.source_letter_date.desc().nulls_last(),
            confirmation_times.c.confirmed_at.desc(),
        )
        .subquery()
    )
    statement = (
        select(UserAuthorityCase, newest_rows.c.source_letter_date)
        .join(newest_rows, newest_rows.c.case_id == UserAuthorityCase.id)
        .where(UserAuthorityCase.user_id == user_id)
        .order_by(
            newest_rows.c.source_letter_date.desc().nulls_last(),
            newest_rows.c.confirmed_at.desc(),
            UserAuthorityCase.id,
        )
    )
    if authority_id is not None:
        statement = statement.where(UserAuthorityCase.authority_id == authority_id)
    result = await database_session.execute(statement)
    return [
        CaseWithNewestDate(case=case, newest_letter_date=newest_letter_date)
        for case, newest_letter_date in result
    ]


async def find_case_of_user(
    database_session: AsyncSession, case_id: UUID, user_id: UUID
) -> UserAuthorityCase | None:
    """Load one case of this user.

    Args:
        database_session: The session of the caller.
        case_id: The case.
        user_id: The user who asks.

    Returns:
        The case, or `None` when this user has no case with this id.
    """
    return await database_session.scalar(
        select(UserAuthorityCase).where(
            UserAuthorityCase.id == case_id, UserAuthorityCase.user_id == user_id
        )
    )


async def list_reference_numbers_of_user(
    database_session: AsyncSession, user_id: UUID, case_id: UUID | None = None
) -> Sequence[CaseReferenceNumber]:
    """Load the numbers in the history of the cases of a user.

    Args:
        database_session: The session of the caller.
        user_id: The owner of the cases.
        case_id: Only this case. `None` gives the numbers of all cases.

    Returns:
        The rows, the newest letter first. The rows of one letter stand
        together.
    """
    result = await database_session.scalars(
        _select_history(CaseReferenceNumber, user_id, case_id)
    )
    return result.all()


async def list_contact_versions_of_user(
    database_session: AsyncSession, user_id: UUID, case_id: UUID | None = None
) -> Sequence[CaseContactVersion]:
    """Load the contacts in the history of the cases of a user.

    Args:
        database_session: The session of the caller.
        user_id: The owner of the cases.
        case_id: Only this case. `None` gives the contacts of all cases.

    Returns:
        The rows, the newest letter first. A letter has at most one for a case.
    """
    result = await database_session.scalars(
        _select_history(CaseContactVersion, user_id, case_id)
    )
    return result.all()


def _select_history[HistoryRow: (CaseReferenceNumber, CaseContactVersion)](
    history_model: type[HistoryRow], user_id: UUID, case_id: UUID | None
) -> Select[HistoryRow]:
    # The history rows have no user id. The owner stands in the case itself.
    confirmation_times = select_confirmation_times_of_user(user_id)
    statement = (
        select(history_model)
        .join(UserAuthorityCase, UserAuthorityCase.id == history_model.case_id)
        .join(
            confirmation_times,
            confirmation_times.c.header_version_id
            == history_model.source_header_version_id,
        )
        .where(UserAuthorityCase.user_id == user_id)
        .order_by(
            history_model.source_letter_date.desc().nulls_last(),
            confirmation_times.c.confirmed_at.desc(),
            history_model.source_letter_id,
            history_model.id,
        )
    )
    if case_id is not None:
        statement = statement.where(UserAuthorityCase.id == case_id)
    return statement


async def delete_all_cases_of_user(
    database_session: AsyncSession, user_id: UUID
) -> None:
    """Delete every case of a user, with its links and its history.

    Args:
        database_session: The session that holds the lock of the account.
        user_id: The account id.
    """
    await database_session.execute(
        delete(UserAuthorityCase).where(UserAuthorityCase.user_id == user_id)
    )
