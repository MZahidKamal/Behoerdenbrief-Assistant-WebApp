"""API tests: the search text of an admin is in no log line (SECURITY §15).

The text can be an email address, and it stands in the URL. A real server writes
its real access lines here. Every name, email and address is invented.
"""

import logging

import allure
import httpx
import pytest
from fastapi import FastAPI

from app.core.config import load_settings
from app.core.logging import configure_logging
from app.features.billing.constants import SubscriptionStatus
from tests.support.admin_lists import (
    INVOICES_PATH,
    USERS_PATH,
    AdminListTest,
    save_listed_account,
)
from tests.support.admin_requests import fail_every_audit_entry
from tests.support.database_rows import save_subscription_of_user
from tests.support.logging_state import keep_logging_state
from tests.support.real_server import run_real_server

pytestmark = [allure.feature("admin")]

STORY = "SECURITY §15"
SEARCHED_EMAIL = "rahim.search@example.test"


async def test_real_server_logs_no_search_text_and_no_data_of_an_account(
    admin_list_test: AdminListTest,
    access_level_application: FastAPI,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    allure.dynamic.story(STORY)

    # Arrange
    user_id = await save_listed_account(
        admin_list_test.engine,
        email=SEARCHED_EMAIL,
        stripe_customer_id="cus_invented",
    )
    await save_subscription_of_user(
        admin_list_test.engine, user_id, SubscriptionStatus.ACTIVE
    )
    settings = load_settings().model_copy(update={"log_level": "DEBUG"})
    encoded_email = SEARCHED_EMAIL.replace("@", "%40")
    queries = [
        f"search={SEARCHED_EMAIL}",
        f"search={encoded_email}",
        f"search=nobody&page=1&search={encoded_email}",
        f"sear%63h={encoded_email}",
        # Two answers with 422: the search itself, and another parameter.
        f"search={encoded_email}{'q' * 254}",
        f"search={encoded_email}&page=wrong",
    ]

    # Act: at the end one error of the app, which logs a traceback.
    with keep_logging_state():
        configure_logging(settings)
        async with (
            run_real_server(access_level_application) as address,
            httpx.AsyncClient(
                base_url=address, trust_env=False, headers=admin_list_test.header
            ) as client,
        ):
            responses = [await client.get(f"{USERS_PATH}?{query}") for query in queries]
            responses.append(await client.get(INVOICES_PATH))
            fail_every_audit_entry(monkeypatch)
            responses.append(await client.get(f"{USERS_PATH}?{queries[0]}"))
        logging.getLogger("app").debug("the last line of the test")

    # Assert: the search worked, also with the encoded forms.
    statuses = [response.status_code for response in responses]
    assert statuses == [200, 200, 200, 200, 422, 422, 200, 500]
    for response in responses[:4]:
        assert response.json()["total_items"] == 1

    # Assert: the lines are there, but the text is in none of them.
    output = capsys.readouterr().out
    assert "the last line of the test" in output
    assert "GET /api/v1/admin/users?search=*** HTTP" in output
    assert "GET /api/v1/admin/users?search=***&page=1&search=*** HTTP" in output
    assert "GET /api/v1/admin/users?search=***&page=wrong HTTP" in output
    for hidden_text in (
        "rahim.search",
        "Rahim",
        "Uddin",
        "1990-05-17",
        "Musterstraße",
        "cus_invented",
        "sub_",
    ):
        assert hidden_text not in output

    # Assert: no error answer repeats the text.
    for response in (*responses[4:6], responses[7]):
        assert "rahim.search" not in response.text
