"""Integration tests: the triggers that protect a locked version (T-247).

A locked version is the exact letter that the user got (PRD R-09). The rules
are in DATA_MODEL §5 and MEMORY D-336. The last test compares many random
updates with a small model of these rules in plain Python.
"""

import asyncio
from collections import Counter
from datetime import UTC, date, datetime
from random import Random
from uuid import UUID, uuid4

import allure
import pytest
from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.core.database import Base, create_session_factory
from app.core.encryption import (
    EncryptionKeys,
    decrypt_file_content,
    decrypt_text_column_value,
    encrypt_file_content,
    encrypt_text_column_value,
)
from app.features.letters.models import Letter
from app.features.replies.models import ReplyDocument
from tests.factories.letters import INVENTED_ENCRYPTED_VALUE, build_letter
from tests.factories.replies import INVENTED_SENT_ON, build_reply_document
from tests.support.database_errors import get_sqlstate_of_statement
from tests.support.database_rows import add_and_flush, add_new_letter
from tests.support.sessions_at_once import (
    MAXIMUM_WAIT_SECONDS,
    run_second_while_first_is_open,
)

pytestmark = [allure.feature("replies")]

TRIGGER_STORY = "PRD R-09"
NEW_KEY_STORY = "SECURITY §5.3"
TABLE_NAME = "reply_documents"

# The SQLSTATE of `RAISE EXCEPTION` in a trigger, and of a broken CHECK.
TRIGGER_ERROR_SQLSTATE = "P0001"
CHECK_ERROR_SQLSTATE = "23514"

OTHER_TIME = datetime(2026, 12, 1, 8, 0, tzinfo=UTC)

FOLDER = "invented-user/invented-letter"
OLD_PATH = f"{FOLDER}/old-file"
NEW_PATH = f"{FOLDER}/new-file"
# The first byte is the version of the key. The rest is not a real value.
VALUE_WITH_SAME_KEY = b"\x01" + b"x" * (len(INVENTED_ENCRYPTED_VALUE) - 1)
VALUE_WITH_NEW_KEY = b"\x02" + b"x" * (len(INVENTED_ENCRYPTED_VALUE) - 1)

# These three never change, also not in a draft.
IDENTITY_CHANGES: dict[str, object] = {
    "id": UUID("11111111-1111-4111-8111-111111111111"),
    "letter_id": UUID("22222222-2222-4222-8222-222222222222"),
    "created_at": OTHER_TIME,
}
# These never change after the lock.
VERSION_CHANGES: dict[str, object] = {
    "version_number": 2,
    "generation_status": "processing",
    "error_code": "internal_error",
    "work_start_count": 1,
    "delivery_method": "email",
    "generation_requested_at": OTHER_TIME,
    "locked_at": OTHER_TIME,
}
# What the use of a version changes. Each one is also allowed alone.
USE_CHANGES: dict[str, object] = {
    "downloaded_at": OTHER_TIME,
    "emailed_at": OTHER_TIME,
    "email_delivery_status": "queued",
    "email_delivery_start_count": 1,
}
SENT_CHANGES: dict[str, object] = {
    "document_status": "sent",
    "sent_on": INVENTED_SENT_ON,
}
NEW_KEY_CHANGES: dict[str, object] = {
    "german_text_encrypted": VALUE_WITH_NEW_KEY,
    "pdf_storage_path": NEW_PATH,
}
# The user has seen this content, so the lock must not change it.
CHANGES_REFUSED_AT_LOCK: dict[str, object] = {
    "german_text_encrypted": VALUE_WITH_NEW_KEY,
    "pdf_storage_path": NEW_PATH,
    "generation_status": "processing",
    "generation_requested_at": OTHER_TIME,
    "error_code": "internal_error",
    "work_start_count": 1,
}
LOCK_BY_DOWNLOAD: dict[str, object] = {
    "document_status": "locked",
    "version_number": 1,
    "delivery_method": "download",
    "locked_at": OTHER_TIME,
    "downloaded_at": OTHER_TIME,
}
LOCK_BY_EMAIL: dict[str, object] = {
    "document_status": "locked",
    "version_number": 1,
    "delivery_method": "email",
    "locked_at": OTHER_TIME,
    "emailed_at": OTHER_TIME,
    "email_delivery_status": "sent",
    "email_delivery_start_count": 1,
}
ALLOWED_CHANGES: dict[str, dict[str, object]] = {
    "alone": {},
    "with_use": USE_CHANGES,
    "with_new_key": NEW_KEY_CHANGES,
}


async def _add_document(
    session: AsyncSession, document_status: str, **column_values: object
) -> ReplyDocument:
    letter = await add_new_letter(session)
    document = build_reply_document(
        letter.id,
        document_status,
        "ready",
        **({"pdf_storage_path": OLD_PATH} | column_values),
    )
    await add_and_flush(session, document)
    return document


async def _update_document(
    session: AsyncSession, document_id: UUID, **changed_values: object
) -> str | None:
    return await get_sqlstate_of_statement(
        session,
        update(ReplyDocument)
        .where(ReplyDocument.id == document_id)
        .values(**changed_values)
        .execution_options(synchronize_session=False),
    )


async def _read_columns(session: AsyncSession, document_id: UUID) -> dict[str, object]:
    # `updated_at` is left out, because it may always change.
    table = Base.metadata.tables[TABLE_NAME]
    row = (
        (await session.execute(select(table).where(table.c.id == document_id)))
        .mappings()
        .one()
    )
    return {name: value for name, value in row.items() if name != "updated_at"}


def test_trigger_tests_know_every_column_of_documents() -> None:
    allure.dynamic.story(TRIGGER_STORY)

    # A new column must also go into the trigger function and the tests here.
    column_names = {column.name for column in Base.metadata.tables[TABLE_NAME].columns}
    assert column_names == {
        *IDENTITY_CHANGES,
        *VERSION_CHANGES,
        *USE_CHANGES,
        *SENT_CHANGES,
        *NEW_KEY_CHANGES,
        "updated_at",
    }
    # The same for the lock. A CHECK keeps `sent_on` empty in a locked version.
    assert column_names == {
        *IDENTITY_CHANGES,
        *CHANGES_REFUSED_AT_LOCK,
        *LOCK_BY_DOWNLOAD,
        *LOCK_BY_EMAIL,
        "sent_on",
        "updated_at",
    }


@pytest.mark.parametrize("allowed_change", list(ALLOWED_CHANGES))
@pytest.mark.parametrize("document_status", ["locked", "sent"])
@pytest.mark.parametrize("column_name", [*IDENTITY_CHANGES, *VERSION_CHANGES])
async def test_locked_version_refuses_a_change_of_every_fixed_column(
    test_database_session: AsyncSession,
    column_name: str,
    document_status: str,
    allowed_change: str,
) -> None:
    allure.dynamic.story(TRIGGER_STORY)

    # Arrange: alone, and hidden in an update that would be allowed.
    version = await _add_document(test_database_session, document_status)
    columns_before = await _read_columns(test_database_session, version.id)
    changed_values = {
        column_name: (IDENTITY_CHANGES | VERSION_CHANGES)[column_name]
    } | {
        name: value
        for name, value in ALLOWED_CHANGES[allowed_change].items()
        if name != column_name
    }

    # Act
    sqlstate = await _update_document(
        test_database_session, version.id, **changed_values
    )

    # Assert
    assert sqlstate == TRIGGER_ERROR_SQLSTATE
    assert await _read_columns(test_database_session, version.id) == columns_before


@pytest.mark.parametrize("document_status", ["locked", "sent"])
@pytest.mark.parametrize("column_name", list(USE_CHANGES))
async def test_use_may_change_every_single_use_column(
    test_database_session: AsyncSession, column_name: str, document_status: str
) -> None:
    allure.dynamic.story("PRD R-07")
    version = await _add_document(test_database_session, document_status)

    # Act
    sqlstate = await _update_document(
        test_database_session, version.id, **{column_name: USE_CHANGES[column_name]}
    )

    # Assert
    assert sqlstate is None
    columns = await _read_columns(test_database_session, version.id)
    assert columns[column_name] == USE_CHANGES[column_name]


async def test_locked_version_can_become_sent_and_its_date_corrected(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("PRD R-10")
    version = await _add_document(test_database_session, "locked")
    corrected_date = date(2026, 11, 5)

    # Act
    sent_sqlstate = await _update_document(
        test_database_session, version.id, **SENT_CHANGES
    )
    corrected_sqlstate = await _update_document(
        test_database_session, version.id, sent_on=corrected_date
    )

    # Assert
    assert (sent_sqlstate, corrected_sqlstate) == (None, None)
    columns = await _read_columns(test_database_session, version.id)
    assert columns["document_status"] == "sent"
    assert columns["sent_on"] == corrected_date


@pytest.mark.parametrize("document_status", ["draft", "locked", "sent"])
async def test_update_of_updated_at_alone_is_allowed(
    test_database_session: AsyncSession, document_status: str
) -> None:
    allure.dynamic.story("DATA_MODEL §9")

    # Arrange: old times, because `now()` stays the same in one transaction.
    version = await _add_document(
        test_database_session, document_status, updated_at=OTHER_TIME
    )
    columns_before = await _read_columns(test_database_session, version.id)

    # Act: the job for stuck work does this.
    sqlstate = await _update_document(
        test_database_session, version.id, updated_at=func.now()
    )

    # Assert
    assert sqlstate is None
    await test_database_session.refresh(version)
    current_time = await test_database_session.scalar(select(func.now()))
    assert version.updated_at == current_time
    assert await _read_columns(test_database_session, version.id) == columns_before


@pytest.mark.parametrize(
    ("document_status", "new_status"),
    [
        ("draft", "sent"),
        ("locked", "draft"),
        ("sent", "locked"),
        ("sent", "draft"),
    ],
)
async def test_document_status_never_goes_back_or_jumps(
    test_database_session: AsyncSession, document_status: str, new_status: str
) -> None:
    allure.dynamic.story("DATA_MODEL §11")

    # Arrange: all other values fit the new status, so only the trigger can
    # refuse the update.
    document = await _add_document(test_database_session, document_status)
    fitting_document = build_reply_document(document.letter_id, new_status)
    changed_values = {
        column_name: getattr(fitting_document, column_name)
        for column_name in (
            "document_status",
            "version_number",
            "delivery_method",
            "locked_at",
            "downloaded_at",
            "sent_on",
        )
    }

    # Act
    sqlstate = await _update_document(
        test_database_session, document.id, **changed_values
    )

    # Assert
    assert sqlstate == TRIGGER_ERROR_SQLSTATE


async def test_draft_can_change_and_become_locked(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("PRD R-06")
    session = test_database_session
    draft = await _add_document(session, "draft")

    # Act: a new generation, its result, and the lock by a download.
    sqlstates = [
        await _update_document(session, draft.id, **changed_values)
        for changed_values in (
            {"generation_status": "queued", "generation_requested_at": OTHER_TIME},
            {"generation_status": "failed", "error_code": "llm_unavailable"},
            {
                "generation_status": "ready",
                "error_code": None,
                "german_text_encrypted": VALUE_WITH_SAME_KEY,
                "pdf_storage_path": "other-user/other-letter/file",
            },
            LOCK_BY_DOWNLOAD,
        )
    ]

    # Assert
    assert sqlstates == [None, None, None, None]
    columns = await _read_columns(session, draft.id)
    assert columns["document_status"] == "locked"
    assert columns["german_text_encrypted"] == VALUE_WITH_SAME_KEY


@pytest.mark.parametrize(
    "lock_changes", [LOCK_BY_DOWNLOAD, LOCK_BY_EMAIL], ids=["download", "email"]
)
async def test_lock_changes_only_the_columns_of_the_lock(
    test_database_session: AsyncSession, lock_changes: dict[str, object]
) -> None:
    allure.dynamic.story("PRD R-06")
    draft = await _add_document(test_database_session, "draft")
    columns_before = await _read_columns(test_database_session, draft.id)

    # Act
    sqlstate = await _update_document(test_database_session, draft.id, **lock_changes)

    # Assert
    assert sqlstate is None
    columns = await _read_columns(test_database_session, draft.id)
    assert columns == columns_before | lock_changes


@pytest.mark.parametrize("column_name", list(CHANGES_REFUSED_AT_LOCK))
async def test_lock_refuses_a_change_of_what_the_user_has_seen(
    test_database_session: AsyncSession, column_name: str
) -> None:
    allure.dynamic.story(TRIGGER_STORY)
    draft = await _add_document(test_database_session, "draft")
    columns_before = await _read_columns(test_database_session, draft.id)
    changed_values = {column_name: CHANGES_REFUSED_AT_LOCK[column_name]}

    # Act
    sqlstate = await _update_document(
        test_database_session, draft.id, **LOCK_BY_DOWNLOAD, **changed_values
    )

    # Assert
    assert sqlstate == TRIGGER_ERROR_SQLSTATE
    assert await _read_columns(test_database_session, draft.id) == columns_before


@pytest.mark.parametrize("generation_status", ["queued", "processing", "failed"])
async def test_lock_of_a_draft_that_is_not_ready_is_refused(
    test_database_session: AsyncSession, generation_status: str
) -> None:
    allure.dynamic.story("PRD R-05")

    # Arrange: a new generation keeps the old text and PDF of the draft.
    session = test_database_session
    draft = await _add_document(session, "draft")
    error_code = "internal_error" if generation_status == "failed" else None
    await _update_document(
        session, draft.id, generation_status=generation_status, error_code=error_code
    )
    columns_before = await _read_columns(session, draft.id)

    # Act: the lock alone, and a lock that also says that the draft is ready.
    lock_sqlstate = await _update_document(session, draft.id, **LOCK_BY_DOWNLOAD)
    ready_lock_sqlstate = await _update_document(
        session,
        draft.id,
        **LOCK_BY_DOWNLOAD,
        generation_status="ready",
        error_code=None,
    )

    # Assert: a CHECK refuses the first one, and the trigger the second one.
    assert columns_before["generation_status"] == generation_status
    assert columns_before["pdf_storage_path"] == OLD_PATH
    assert lock_sqlstate == CHECK_ERROR_SQLSTATE
    assert ready_lock_sqlstate == TRIGGER_ERROR_SQLSTATE
    assert await _read_columns(session, draft.id) == columns_before


@pytest.mark.parametrize("column_name", list(IDENTITY_CHANGES))
async def test_draft_refuses_a_change_of_its_identity(
    test_database_session: AsyncSession, column_name: str
) -> None:
    allure.dynamic.story(TRIGGER_STORY)
    draft = await _add_document(test_database_session, "draft")

    # Act
    sqlstate = await _update_document(
        test_database_session, draft.id, **{column_name: IDENTITY_CHANGES[column_name]}
    )

    # Assert
    assert sqlstate == TRIGGER_ERROR_SQLSTATE


@pytest.mark.parametrize("document_status", ["locked", "sent"])
async def test_version_can_get_a_new_key_for_text_and_pdf_together(
    test_database_session: AsyncSession, document_status: str
) -> None:
    allure.dynamic.story(NEW_KEY_STORY)

    # Arrange: text and PDF are really encrypted with key version 1. The keys
    # are invented.
    session = test_database_session
    german_text = "Sehr geehrte Damen und Herren, \u00e4 \u00f6 \u00fc \u00df"
    pdf_content = b"%PDF-1.7 invented content"
    old_keys = EncryptionKeys(keys_by_version={1: b"1" * 32}, current_version=1)
    new_keys = EncryptionKeys(
        keys_by_version={1: b"1" * 32, 2: b"2" * 32}, current_version=2
    )
    document_id = uuid4()
    column = (TABLE_NAME, "german_text_encrypted", document_id)
    old_text_value = encrypt_text_column_value(german_text, *column, old_keys)
    old_file = encrypt_file_content(pdf_content, "replies", OLD_PATH, old_keys)
    await _add_document(
        session,
        document_status,
        id=document_id,
        german_text_encrypted=old_text_value,
    )
    columns_before = await _read_columns(session, document_id)

    # Act: read both with the old key and write both with the new one.
    new_text_value = encrypt_text_column_value(
        decrypt_text_column_value(old_text_value, *column, new_keys),
        *column,
        new_keys,
    )
    new_file = encrypt_file_content(
        decrypt_file_content(old_file, "replies", OLD_PATH, new_keys),
        "replies",
        NEW_PATH,
        new_keys,
    )
    text_only = await _update_document(
        session, document_id, german_text_encrypted=new_text_value
    )
    path_only = await _update_document(session, document_id, pdf_storage_path=NEW_PATH)
    both = await _update_document(
        session,
        document_id,
        german_text_encrypted=new_text_value,
        pdf_storage_path=NEW_PATH,
    )

    # Assert: only both together are allowed, and nothing else has changed.
    assert (text_only, path_only) == (TRIGGER_ERROR_SQLSTATE, TRIGGER_ERROR_SQLSTATE)
    assert both is None
    assert await _read_columns(session, document_id) == columns_before | {
        "german_text_encrypted": new_text_value,
        "pdf_storage_path": NEW_PATH,
    }
    assert new_text_value[0] == new_file[0] == 2
    assert decrypt_text_column_value(new_text_value, *column, new_keys) == german_text
    assert decrypt_file_content(new_file, "replies", NEW_PATH, new_keys) == pdf_content


@pytest.mark.parametrize(
    "changed_values",
    [
        {"german_text_encrypted": VALUE_WITH_SAME_KEY},
        {"german_text_encrypted": VALUE_WITH_NEW_KEY},
        {"pdf_storage_path": NEW_PATH},
        NEW_KEY_CHANGES | {"german_text_encrypted": VALUE_WITH_SAME_KEY},
        NEW_KEY_CHANGES | {"german_text_encrypted": VALUE_WITH_NEW_KEY + b"x"},
        NEW_KEY_CHANGES | {"german_text_encrypted": VALUE_WITH_NEW_KEY[:-1]},
        NEW_KEY_CHANGES | {"german_text_encrypted": b""},
        NEW_KEY_CHANGES | {"pdf_storage_path": f"{FOLDER}/deeper/new-file"},
        NEW_KEY_CHANGES | {"pdf_storage_path": "invented-user/other/new-file"},
        NEW_KEY_CHANGES | {"pdf_storage_path": "other/invented-letter/new-file"},
        NEW_KEY_CHANGES | {"pdf_storage_path": "new-file"},
        {"german_text_encrypted": None, "pdf_storage_path": None},
        *(
            NEW_KEY_CHANGES | {column_name: value}
            for column_name, value in USE_CHANGES.items()
        ),
        NEW_KEY_CHANGES | SENT_CHANGES,
        {"german_text_encrypted": VALUE_WITH_SAME_KEY} | SENT_CHANGES,
    ],
    ids=[
        "text_with_same_key",
        "new_key_without_path",
        "path_without_new_key",
        "path_and_text_with_same_key",
        "longer_text",
        "shorter_text",
        "empty_text",
        "deeper_folder",
        "folder_of_another_letter",
        "folder_of_another_user",
        "no_folder",
        "null",
        *(f"new_key_and_{column_name}" for column_name in USE_CHANGES),
        "new_key_and_sent",
        "changed_text_and_sent",
    ],
)
async def test_locked_version_refuses_every_other_change_of_its_content(
    test_database_session: AsyncSession, changed_values: dict[str, object]
) -> None:
    allure.dynamic.story(TRIGGER_STORY)
    version = await _add_document(test_database_session, "locked")
    columns_before = await _read_columns(test_database_session, version.id)

    # Act
    sqlstate = await _update_document(
        test_database_session, version.id, **changed_values
    )

    # Assert
    assert sqlstate == TRIGGER_ERROR_SQLSTATE
    assert await _read_columns(test_database_session, version.id) == columns_before


async def test_sent_date_of_a_sent_version_cannot_change_with_a_new_key(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(TRIGGER_STORY)
    version = await _add_document(test_database_session, "sent")

    # Act
    sqlstate = await _update_document(
        test_database_session,
        version.id,
        **NEW_KEY_CHANGES,
        sent_on=date(2026, 11, 5),
    )

    # Assert
    assert sqlstate == TRIGGER_ERROR_SQLSTATE


@pytest.mark.parametrize("document_status", ["locked", "sent"])
async def test_locked_version_alone_cannot_be_deleted(
    test_database_session: AsyncSession, document_status: str
) -> None:
    allure.dynamic.story(TRIGGER_STORY)
    version = await _add_document(test_database_session, document_status)

    # Act
    sqlstate = await get_sqlstate_of_statement(
        test_database_session,
        delete(ReplyDocument).where(ReplyDocument.id == version.id),
    )

    # Assert
    assert sqlstate == TRIGGER_ERROR_SQLSTATE


async def test_draft_alone_can_be_deleted(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("PRD E-09")

    # Arrange: the version of the same letter must stay.
    version = await _add_document(test_database_session, "sent")
    draft = build_reply_document(version.letter_id)
    await add_and_flush(test_database_session, draft)

    # Act
    sqlstate = await get_sqlstate_of_statement(
        test_database_session, delete(ReplyDocument).where(ReplyDocument.id == draft.id)
    )

    # Assert
    assert sqlstate is None
    document_ids = await test_database_session.scalars(select(ReplyDocument.id))
    assert document_ids.all() == [version.id]


async def test_delete_of_all_letters_of_a_user_takes_all_documents(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("H-04")

    # Arrange: two letters of one user, and one letter of another user.
    session = test_database_session
    first_letter = await add_new_letter(session)
    second_letter = build_letter(first_letter.user_id)
    await add_and_flush(session, second_letter)
    for document in (
        build_reply_document(first_letter.id, "sent"),
        build_reply_document(first_letter.id, "locked", version_number=2),
        build_reply_document(first_letter.id),
        build_reply_document(second_letter.id, "locked"),
    ):
        await add_and_flush(session, document)
    other_version_id = (await _add_document(session, "sent")).id

    # Act: the deletion of an account keeps the row in `users` and deletes the
    # letters.
    sqlstate = await get_sqlstate_of_statement(
        session, delete(Letter).where(Letter.user_id == first_letter.user_id)
    )

    # Assert
    assert sqlstate is None
    document_ids = await session.scalars(select(ReplyDocument.id))
    assert document_ids.all() == [other_version_id]


async def test_second_lock_of_the_same_draft_at_once_is_refused(
    test_database_session: AsyncSession, engine: AsyncEngine
) -> None:
    allure.dynamic.story("PRD R-08")

    # Arrange: two clicks on "Download" at the same moment.
    draft = await _add_document(test_database_session, "draft")
    draft_id = draft.id
    await test_database_session.commit()
    create_session = create_session_factory(engine)
    lock_changes: dict[str, object] = {
        "document_status": "locked",
        "delivery_method": "download",
        "locked_at": func.clock_timestamp(),
        "downloaded_at": func.clock_timestamp(),
    }

    # Act: the second click waits for the row of the first one.
    async with (
        asyncio.timeout(MAXIMUM_WAIT_SECONDS),
        create_session() as first_session,
        create_session() as second_session,
    ):
        first_sqlstate = await _update_document(
            first_session, draft_id, version_number=1, **lock_changes
        )
        second_sqlstate, second_has_waited = await run_second_while_first_is_open(
            engine,
            first_session,
            _update_document(
                second_session, draft_id, version_number=2, **lock_changes
            ),
            first_commits=True,
        )

    # Assert
    assert (first_sqlstate, second_sqlstate) == (None, TRIGGER_ERROR_SQLSTATE)
    assert second_has_waited is True
    columns = await _read_columns(test_database_session, draft_id)
    assert columns["version_number"] == 1


# --- Random updates against a model in plain Python ---

RANDOM_SEED = 247
RANDOM_UPDATE_COUNT = 1_500
UPDATES_PER_DOCUMENT = 12
# Fewer cases of one kind would prove little about it.
MINIMUM_COUNT_OF_EACH_KIND = 15

ALLOWED_KINDS = {"nothing", "draft", "lock", "use", "send", "new_key"}
REFUSED_KINDS = {
    "refused_identity",
    "refused_status",
    "refused_lock",
    "refused_version",
    "refused_text_without_path",
    "refused_path_without_text",
    "refused_content",
    "refused_check",
}


def _breaks_a_check(columns: dict[str, object]) -> bool:
    # The CHECKs of the table, written again in Python. The random values are
    # always allowed values, so those checks are not here.
    status = columns["document_status"]
    is_draft = status == "draft"
    generation_status = columns["generation_status"]
    has_text = columns["german_text_encrypted"] is not None
    has_path = columns["pdf_storage_path"] is not None
    email_status = columns["email_delivery_status"]
    has_delivery = (
        columns["downloaded_at"] is not None
        or columns["emailed_at"] is not None
        or email_status is not None
        or columns["email_delivery_start_count"] != 0
    )
    return (
        (columns["error_code"] is not None) != (generation_status == "failed")
        or has_text != has_path
        or (generation_status == "ready" and not has_text)
        or (not is_draft and generation_status != "ready")
        or (columns["version_number"] is None) != is_draft
        or (columns["delivery_method"] is None) != is_draft
        or (columns["locked_at"] is None) != is_draft
        or (is_draft and has_delivery)
        or (columns["sent_on"] is not None) != (status == "sent")
        or (columns["delivery_method"] == "email" and email_status is None)
        or (email_status == "sent" and columns["emailed_at"] is None)
    )


def _is_new_key(old: dict[str, object], new: dict[str, object]) -> bool:
    old_text, new_text = old["german_text_encrypted"], new["german_text_encrypted"]
    if not isinstance(old_text, bytes) or not isinstance(new_text, bytes):
        return False
    return (
        old_text[0] != new_text[0]
        and len(old_text) == len(new_text)
        and str(old["pdf_storage_path"]).rsplit("/", 1)[0]
        == str(new["pdf_storage_path"]).rsplit("/", 1)[0]
    )


def _name_the_kind(old: dict[str, object], new: dict[str, object]) -> str:
    # What the triggers and the checks must do with this update.
    changed = {name for name in old if old[name] != new[name]}
    old_status, new_status = old["document_status"], new["document_status"]
    if changed & set(IDENTITY_CHANGES):
        return "refused_identity"
    if (old_status, new_status) not in {
        ("draft", "draft"),
        ("draft", "locked"),
        ("locked", "locked"),
        ("locked", "sent"),
        ("sent", "sent"),
    }:
        return "refused_status"
    is_lock = (old_status, new_status) == ("draft", "locked")
    if is_lock and changed & set(CHANGES_REFUSED_AT_LOCK):
        return "refused_lock"
    if old_status != "draft":
        if changed & set(VERSION_CHANGES):
            return "refused_version"
        changed_content = changed & set(NEW_KEY_CHANGES)
        if changed_content == {"german_text_encrypted"}:
            return "refused_text_without_path"
        if changed_content == {"pdf_storage_path"}:
            return "refused_path_without_text"
        if changed_content:
            is_allowed = changed == changed_content and _is_new_key(old, new)
            return "new_key" if is_allowed else "refused_content"
    if _breaks_a_check(new):
        return "refused_check"
    if not changed:
        return "nothing"
    if old_status == "draft":
        return "draft" if new_status == "draft" else "lock"
    return "use" if new_status == old_status else "send"


def _choose_random_changes(
    random: Random, old: dict[str, object], update_number: int
) -> dict[str, object]:
    # Mostly a change that makes sense, sometimes with one more random column.
    letter_folder = random.choice([FOLDER, FOLDER, FOLDER, "invented-user/other"])
    new_text = bytes([random.randint(1, 3)]) + b"t" * random.choice([20, 20, 20, 21])
    new_path = f"{letter_folder}/{update_number}"
    emailed_at = random.choice([None, OTHER_TIME])
    single_changes: list[dict[str, object]] = [
        {"id": uuid4()},
        {"letter_id": uuid4()},
        {"created_at": OTHER_TIME},
        {"version_number": random.choice([None, 1, 2])},
        {"generation_status": random.choice(["queued", "processing", "ready"])},
        {"generation_status": "failed", "error_code": "internal_error"},
        {"error_code": None},
        {"work_start_count": random.randint(0, 2)},
        {"delivery_method": random.choice([None, "download", "email"])},
        {"generation_requested_at": OTHER_TIME},
        {"locked_at": random.choice([None, OTHER_TIME])},
        {"document_status": random.choice(["draft", "locked", "sent"])},
        {"sent_on": random.choice([None, date(2026, 11, random.randint(1, 30))])},
        {"german_text_encrypted": new_text},
        {"pdf_storage_path": new_path},
    ]
    new_content: dict[str, object] = random.choice(
        [
            {"german_text_encrypted": new_text},
            {"pdf_storage_path": new_path},
            {"german_text_encrypted": new_text, "pdf_storage_path": new_path},
        ]
    )
    lock: dict[str, object] = random.choice(
        [LOCK_BY_DOWNLOAD, LOCK_BY_EMAIL, LOCK_BY_DOWNLOAD | new_content]
    )
    useful_changes: list[dict[str, object]] = [
        {},
        {"german_text_encrypted": new_text, "pdf_storage_path": new_path},
        new_content,
        lock if old["document_status"] == "draft" else {},
        lock if old["document_status"] == "draft" else SENT_CHANGES,
        SENT_CHANGES,
        {"downloaded_at": random.choice([None, OTHER_TIME])},
        {
            "email_delivery_status": random.choice(["queued", "sent", "failed"]),
            "email_delivery_start_count": random.randint(0, 3),
            "emailed_at": emailed_at,
        },
    ]
    changes = dict(random.choice(useful_changes))
    if random.random() < 0.4:
        changes |= random.choice(single_changes)
    return changes


async def test_random_updates_match_the_model_of_the_rules(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(TRIGGER_STORY)

    # Arrange
    session = test_database_session
    random = Random(RANDOM_SEED)  # noqa: S311  (test data, no secret)
    kind_counts: Counter[str] = Counter()
    document_id = uuid4()

    for update_number in range(RANDOM_UPDATE_COUNT):
        if update_number % UPDATES_PER_DOCUMENT == 0:
            document = await _add_document(
                session,
                random.choice(["draft", "draft", "locked", "sent"]),
                german_text_encrypted=b"\x01" + b"t" * 20,
                pdf_storage_path=f"{FOLDER}/first-{update_number}",
            )
            document_id = document.id
        old = await _read_columns(session, document_id)
        changes = _choose_random_changes(random, old, update_number)
        new = old | changes
        kind = _name_the_kind(old, new)
        kind_counts[kind] += 1

        # Act: an update without a change still runs through the trigger.
        sqlstate = await _update_document(
            session, document_id, **(changes or {"updated_at": func.now()})
        )

        # Assert: the database gives the answer of the model, and a refused
        # update changes nothing.
        expected_sqlstate = {
            "refused_check": CHECK_ERROR_SQLSTATE,
            **dict.fromkeys(ALLOWED_KINDS),
        }.get(kind, TRIGGER_ERROR_SQLSTATE)
        assert (update_number, kind, sqlstate) == (
            update_number,
            kind,
            expected_sqlstate,
        )
        expected_columns = new if kind in ALLOWED_KINDS else old
        assert await _read_columns(session, document_id) == expected_columns

    # Assert: every kind really occurred, so no rule passed by chance.
    print(f"Random updates by kind: {dict(sorted(kind_counts.items()))}")
    assert set(kind_counts) == ALLOWED_KINDS | REFUSED_KINDS
    assert min(kind_counts.values()) >= MINIMUM_COUNT_OF_EACH_KIND
