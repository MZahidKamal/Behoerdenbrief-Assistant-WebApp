"""Unit test for the count per user in `app/core/upload_places.py`.

The places with real requests: `tests/api/test_letter_upload_places.py`.
"""

from uuid import uuid4

import allure
import pytest

from app.core import upload_places
from app.core.upload_places import UploadAlreadyRunningError, UploadPlaces

pytestmark = [allure.feature("server")]


async def test_hold_place_still_counts_the_other_upload_of_the_user(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    allure.dynamic.story("SECURITY §11")
    # With the real limit of 1, a user never has another upload. The count must
    # also be right when the constant gets a higher value.
    monkeypatch.setattr(upload_places, "MAXIMUM_UPLOADS_AT_ONCE_PER_USER", 2)
    places = UploadPlaces()
    user_id = uuid4()

    async with places.hold_place(user_id):
        async with places.hold_place(user_id):
            pass

        # The first upload still runs, so there is room for one more, not two.
        async with places.hold_place(user_id):
            with pytest.raises(UploadAlreadyRunningError):
                async with places.hold_place(user_id):
                    pass
