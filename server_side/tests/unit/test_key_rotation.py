"""Unit tests: the parts of the change to a new encryption key (SECURITY §5.3).

The task tests run the whole change with the TestDB.
"""

from uuid import UUID

import allure
import pytest

from app.core import encryption
from app.core.database import Base
from app.core.encryption import (
    DecryptionFailedError,
    encrypt_bytes,
    have_files_same_content,
    reencrypt_column_value,
)
from app.key_rotation.columns import (
    COLUMNS_THAT_CHANGE_WITH_A_FILE,
    list_encrypted_tables,
)
from app.key_rotation.progress import RotationProgress, StepResult
from tests.support.key_rotation import ENCRYPTED_COLUMNS, OLD_AND_NEW_KEYS

pytestmark = [allure.feature("server")]

ROTATION_STORY = "SECURITY §5.3"
ROW_ID = UUID("11111111-1111-4111-8111-111111111111")


def test_every_encrypted_column_of_today_is_in_the_list() -> None:
    allure.dynamic.story(ROTATION_STORY)

    found_columns = {
        (encrypted_table.table.name, column.name)
        for encrypted_table in list_encrypted_tables()
        for column in encrypted_table.columns
    }

    # The text of a document changes together with its PDF, so it is named.
    special_columns = {("reply_documents", "german_text_encrypted")}
    assert special_columns == COLUMNS_THAT_CHANGE_WITH_A_FILE
    assert found_columns.isdisjoint(special_columns)
    assert found_columns | special_columns == {
        (table_name, column_name)
        for table_name, (_id_column, column_names) in ENCRYPTED_COLUMNS.items()
        for column_name in column_names
    }
    assert {
        encrypted_table.table.name: encrypted_table.id_column.name
        for encrypted_table in list_encrypted_tables()
    } == {
        table_name: id_column
        for table_name, (id_column, _column_names) in ENCRYPTED_COLUMNS.items()
        if table_name != "reply_documents"
    }


def test_every_binary_column_has_the_ending_of_an_encrypted_one() -> None:
    allure.dynamic.story(ROTATION_STORY)

    # A binary column with another name would be missing in the list.
    binary_columns = [
        column.name
        for table in Base.metadata.tables.values()
        for column in table.columns
        if column.type.python_type is bytes
    ]

    assert len(binary_columns) == 18
    assert [name for name in binary_columns if not name.endswith("_encrypted")] == []


def test_a_new_value_with_other_content_is_refused(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    allure.dynamic.story(ROTATION_STORY)
    associated_data = f"column|users|city_encrypted|{ROW_ID}".encode()
    old_value = encrypt_bytes("Köln".encode(), associated_data, OLD_AND_NEW_KEYS)
    other_value = encrypt_bytes(b"Bonn", associated_data, OLD_AND_NEW_KEYS)
    monkeypatch.setattr(encryption, "encrypt_bytes", lambda *_arguments: other_value)

    with pytest.raises(DecryptionFailedError, match="other content"):
        reencrypt_column_value(
            old_value, "users", "city_encrypted", ROW_ID, OLD_AND_NEW_KEYS
        )


@pytest.mark.parametrize(
    ("second_content", "is_same"), [(b"page", True), (b"pagE", False), (b"", False)]
)
def test_two_files_are_compared_by_their_plain_content(
    second_content: bytes, is_same: bool
) -> None:
    allure.dynamic.story(ROTATION_STORY)
    contents = {
        path: encrypt_bytes(content, f"file|letters|{path}".encode(), OLD_AND_NEW_KEYS)
        for path, content in (("old/path", b"page"), ("new/path", second_content))
    }

    assert have_files_same_content(contents, "letters", OLD_AND_NEW_KEYS) is is_same


@pytest.mark.parametrize("after_id", [None, ROW_ID])
def test_the_progress_survives_the_way_through_the_queue(
    after_id: UUID | None,
) -> None:
    allure.dynamic.story("MEMORY K-98")
    progress = RotationProgress(
        key_version=2,
        step_name="change_columns:users",
        after_id=after_id,
        changed_count=1,
        still_old_count=2,
        unreadable_count=3,
    )

    assert RotationProgress.from_message(progress.to_message()) == progress


@pytest.mark.parametrize(
    ("step_name", "result", "can_be_removed"),
    [
        (None, StepResult(changed_count=5), True),
        (None, StepResult(still_old_count=1), False),
        (None, StepResult(unreadable_count=1), False),
        ("count_files:letter_pages", StepResult(), False),
    ],
    ids=["all_done", "one_is_old", "one_is_unreadable", "not_finished"],
)
def test_the_old_key_can_go_only_after_a_clean_count(
    step_name: str | None, result: StepResult, can_be_removed: bool
) -> None:
    allure.dynamic.story(ROTATION_STORY)

    progress = RotationProgress(key_version=2, step_name=step_name).add(result)

    assert progress.can_old_key_be_removed is can_be_removed
