"""Fixed values of the `file_deletion` feature (DATA_MODEL §3.13)."""

from datetime import timedelta
from typing import Final

# The full name of the task, because a service cannot import it.
DELETE_PENDING_FILES_TASK_NAME: Final = (
    "app.features.file_deletion.tasks.delete_pending_files"
)

# An upload or a worker that was already running can still store a file after
# the deletion. So a row stays for this time, and its file is deleted once more
# before the row goes. It is longer than the longest upload and the longest task.
PENDING_ROWS_KEPT_FOR: Final = timedelta(hours=1)

# A file that was replaced by a copy stays for this time, because somebody can
# still hold its path. It is longer than a download token (15 minutes) and the
# longest task (30 minutes), and those are the only two that keep a path.
REPLACED_FILE_KEPT_FOR: Final = timedelta(hours=1)

# How much of that time must be left when a new file is taken off the list. One
# transaction ends long before it, so no run of the job can delete the file then.
SMALLEST_REST_TO_TAKE_BACK: Final = timedelta(minutes=10)

# The storage takes at most 1,000 paths in one request.
PENDING_FILES_PER_BATCH: Final = 1000

# How long the job waits for a row that another run has locked.
PENDING_FILES_LOCK_TIMEOUT: Final = timedelta(seconds=5)
