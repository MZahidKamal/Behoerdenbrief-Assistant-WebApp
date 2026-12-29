"""The page files of letters, for the job with a new encryption key."""

from typing import Final

from app.core.key_rotation import RotatedFiles
from app.features.letters import repository
from app.features.letters.models import LetterPage
from app.integrations.storage.base import StorageBucket

LETTER_PAGE_FILES: Final = RotatedFiles(
    table_name=LetterPage.__tablename__,
    path_column_name=LetterPage.storage_path.key,
    text_column_name=None,
    bucket=StorageBucket.LETTERS,
    find_next=repository.find_page_with_old_key,
    lock_row=repository.lock_page_file,
    save_new_file=repository.save_new_page_file,
)
