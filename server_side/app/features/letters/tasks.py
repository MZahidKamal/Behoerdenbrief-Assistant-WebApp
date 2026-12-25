"""Background tasks of the `letters` feature (ARCHITECTURE §7.1)."""

import logging

from app.features.letters.constants import PROCESS_LETTER_TASK_NAME
from app.worker.celery_app import celery_app

logger = logging.getLogger(__name__)


# A plain task and not `create_background_task`: that would register the work,
# and the job for stuck work would send every waiting letter again and at the
# end mark it as failed. T-219 builds the real task.
@celery_app.task(name=PROCESS_LETTER_TASK_NAME, shared=False)
def process_letter(letter_id: str) -> None:
    """Take a letter from the queue and leave it as it is.

    It has the final name and argument, so the upload does not change when the
    real work comes.

    Args:
        letter_id: The id of the letter.
    """
    logger.info("A letter waits for its processing", extra={"letter_id": letter_id})
