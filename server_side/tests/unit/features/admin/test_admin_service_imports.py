"""Unit test: the audit helper imports no other feature.

`billing`, `users`, `knowledge` and others import `admin.service` to write an
audit entry. The lists of the admin panel import those features. So the helper
may never reach the lists, or there would be a circle (ARCHITECTURE §5).
"""

import allure

from tests.support.module_imports import find_reached_modules

pytestmark = [allure.feature("admin")]


def test_admin_service_reaches_no_other_feature() -> None:
    allure.dynamic.story("ARCHITECTURE §5")

    reached_modules = find_reached_modules("app.features.admin.service")

    assert "app.features.admin.repository" in reached_modules
    assert not [
        name
        for name in reached_modules
        if name.startswith("app.features.")
        and not name.startswith("app.features.admin")
    ]
    assert "app.features.admin.overview_service" not in reached_modules
