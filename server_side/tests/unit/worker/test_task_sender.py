"""Unit tests for the task sender of the API in `app/worker/task_sender.py`."""

import asyncio
import socket
import time
from uuid import UUID

import allure
import pytest
from celery import Celery
from kombu.exceptions import OperationalError

from app.core.background_task_sender import (
    BackgroundTaskNotSentError,
    BackgroundTaskSender,
)
from app.worker.task_sender import CeleryTaskSender

pytestmark = [allure.feature("server")]

WORK_ID = UUID("0b9d6a51-7c2e-4f83-a1d4-6e5f7a8b9c0d")


async def test_send_task_puts_only_the_id_into_the_queue() -> None:
    allure.dynamic.story("RULES §4.4")

    # Arrange: a queue in the memory of this process.
    celery_app = Celery("sender-test", broker="memory://")
    task_sender = CeleryTaskSender(celery_app)

    # Act
    await task_sender.send_task("tests.example", WORK_ID)

    # Assert
    with (
        celery_app.connection_for_read() as connection,
        connection.SimpleQueue("celery") as queue,
    ):
        message = queue.get(block=False)
        message.ack()
        assert queue.qsize() == 0
    arguments, keyword_arguments, _ = message.payload
    assert message.headers.get("task") == "tests.example"
    assert arguments == [str(WORK_ID)]
    assert keyword_arguments == {}
    assert isinstance(task_sender, BackgroundTaskSender)


async def test_send_task_without_an_id_sends_no_arguments() -> None:
    allure.dynamic.story("ARCHITECTURE §7.10")

    # Arrange: such a task looks into the database for its work.
    celery_app = Celery("sender-test", broker="memory://no-arguments")

    # Act
    await CeleryTaskSender(celery_app).send_task("tests.example")

    # Assert
    with (
        celery_app.connection_for_read() as connection,
        connection.SimpleQueue("celery") as queue,
    ):
        message = queue.get(block=False)
        message.ack()
    arguments, keyword_arguments, _ = message.payload
    assert message.headers.get("task") == "tests.example"
    assert arguments == []
    assert keyword_arguments == {}


async def test_provider_ids_are_the_arguments_in_their_order() -> None:
    allure.dynamic.story("RULES §4.4")

    # Arrange
    celery_app = Celery("sender-test", broker="memory://provider-ids")

    # Act
    await CeleryTaskSender(celery_app).send_task_with_provider_ids(
        "tests.example", ("evt_1", "invoice.paid", "cus_1")
    )

    # Assert
    with (
        celery_app.connection_for_read() as connection,
        connection.SimpleQueue("celery") as queue,
    ):
        message = queue.get(block=False)
        message.ack()
    arguments, keyword_arguments, _ = message.payload
    assert message.headers.get("task") == "tests.example"
    assert (arguments, keyword_arguments) == (["evt_1", "invoice.paid", "cus_1"], {})


async def test_lost_queue_gives_our_own_error_for_provider_ids() -> None:
    allure.dynamic.story("RULES §4.3")

    # Arrange: nobody listens at this port.
    with socket.create_server(("127.0.0.1", 0)) as closed_server:
        port = closed_server.getsockname()[1]
    celery_app = Celery("sender-test", broker=f"redis://127.0.0.1:{port}/1")
    task_sender = CeleryTaskSender(celery_app, socket_timeout_seconds=0.2)

    # Act and assert: the route turns this error into an answer 503.
    with pytest.raises(BackgroundTaskNotSentError):
        await task_sender.send_task_with_provider_ids("tests.example", ("evt_1",))


async def test_send_task_gives_up_when_the_queue_never_answers() -> None:
    allure.dynamic.story("RULES §4.3")

    # Arrange: this server accepts a connection, but it stays silent. Without
    # a limit, the send would wait for ever.
    with socket.create_server(("127.0.0.1", 0), backlog=20) as silent_server:
        port = silent_server.getsockname()[1]
        celery_app = Celery("sender-test", broker=f"redis://127.0.0.1:{port}/1")
        task_sender = CeleryTaskSender(celery_app, socket_timeout_seconds=0.2)
        started_at = time.monotonic()

        # Act: the event loop must stay free for other requests meanwhile.
        send = asyncio.create_task(task_sender.send_task("tests.example", WORK_ID))
        await asyncio.sleep(0.05)
        first_pause_seconds = time.monotonic() - started_at
        finished_sends, _ = await asyncio.wait({send}, timeout=10)

    # Assert: a blocked loop would need about 0.6 seconds for the first pause.
    assert first_pause_seconds < 0.4
    assert finished_sends == {send}
    assert isinstance(send.exception(), OperationalError)
