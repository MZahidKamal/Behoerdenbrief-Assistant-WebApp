"""Unit tests: the parts of the deletion jobs and their imports (T-234, T-337)."""

import allure

from app.core.config import get_settings
from app.features.file_deletion import tasks as file_deletion_tasks
from app.features.users import tasks as users_tasks
from app.integrations.authentication.supabase import SupabaseAuthenticationAdapter
from app.integrations.storage.supabase import SupabaseStorageAdapter
from tests.support.allure_stories import story
from tests.support.module_imports import find_reached_modules

pytestmark = [allure.feature("users")]


@story("ARCHITECTURE §7.4")
def test_the_jobs_get_the_real_storage_and_the_real_login_service() -> None:
    """Nothing here calls an outside service."""
    settings = get_settings()

    assert isinstance(
        file_deletion_tasks.build_storage_adapter(settings), SupabaseStorageAdapter
    )
    assert isinstance(
        users_tasks.build_authentication_adapter(settings),
        SupabaseAuthenticationAdapter,
    )


@story("ARCHITECTURE §4.2")
def test_every_feature_can_hand_over_files() -> None:
    """`file_deletion` imports no other feature, so no circle can appear."""
    reached_modules = find_reached_modules("app.features.file_deletion.service")

    # The empty case would also pass without this line.
    assert "app.features.file_deletion.repository" in reached_modules
    assert not [
        name
        for name in reached_modules
        if name.startswith("app.features.")
        and not name.startswith("app.features.file_deletion")
    ]


@story("ARCHITECTURE §4.2")
def test_the_letters_never_reach_the_deletion_of_an_account() -> None:
    """The deletion asks `letters`, and `letters` asks `users.service`."""
    deletion_module = "app.features.users.account_deletion_service"

    assert deletion_module in find_reached_modules("app.features.users.router")
    for start_module in ("app.features.users.service", "app.features.letters.service"):
        assert deletion_module not in find_reached_modules(start_module), start_module
