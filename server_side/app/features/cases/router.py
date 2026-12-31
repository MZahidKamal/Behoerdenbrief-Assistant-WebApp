"""Routes of the `cases` feature (API_DESIGN §4.4).

The app includes this router with the prefix `/api/v1`.
"""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query

from app.core.dependencies import CurrentUser, DatabaseSession, get_encryption_keys
from app.core.encryption import EncryptionKeys
from app.core.exceptions import describe_problem_answer
from app.features.cases import service
from app.features.cases.schemas import (
    CaseListResponse,
    CaseResponse,
    CaseSummaryResponse,
)

router = APIRouter(tags=["cases"])


@router.get("/cases", operation_id="list_cases")
async def list_cases(
    current_user: CurrentUser,
    database_session: DatabaseSession,
    encryption_keys: Annotated[EncryptionKeys, Depends(get_encryption_keys)],
    authority_id: Annotated[
        UUID | None, Query(description="Only the cases at this authority.")
    ] = None,
) -> CaseListResponse:
    """List the own cases (API_DESIGN §4.4).

    Access: User, also with a read-only account. The cases come by the name of
    the authority, then the newest letter date first. Cases without any letter
    date come last. An unknown authority gives an empty list.

    Args:
        current_user: The user who asks.
        database_session: The session of the request.
        encryption_keys: The keys for the numbers.
        authority_id: Only the cases at this authority, or nothing for all.

    Returns:
        All cases of the user.
    """
    cases = await service.list_cases(
        database_session,
        user_id=current_user.user.id,
        authority_id=authority_id,
        encryption_keys=encryption_keys,
    )
    return CaseListResponse(
        items=[
            CaseSummaryResponse.model_validate(case, from_attributes=True)
            for case in cases
        ]
    )


@router.get(
    "/cases/{case_id}",
    operation_id="get_case",
    responses={404: describe_problem_answer("The user has no case with this id.")},
)
async def get_case(
    case_id: UUID,
    current_user: CurrentUser,
    database_session: DatabaseSession,
    encryption_keys: Annotated[EncryptionKeys, Depends(get_encryption_keys)],
) -> CaseResponse:
    """Show one case with its numbers and contacts (API_DESIGN §4.4).

    Access: User, also with a read-only account. The newest letter comes first,
    and letters without a date come last. For each kind, every number of the
    newest letter with this kind is current. The case of another user and an
    unknown id give the same `404 not_found`.

    Args:
        case_id: The case.
        current_user: The user who asks.
        database_session: The session of the request.
        encryption_keys: The keys for the numbers and contacts.

    Returns:
        The case with its history.
    """
    case = await service.get_case(
        database_session,
        user_id=current_user.user.id,
        case_id=case_id,
        encryption_keys=encryption_keys,
    )
    return CaseResponse.model_validate(case, from_attributes=True)
