"""Unit tests: two knowledge modules never reach `authorities` (MEMORY D-218).

`authorities` imports both modules, and other knowledge services import
`authorities`. The tests read the import lines of the files.
"""

import allure

from tests.support.module_imports import find_reached_modules

pytestmark = [allure.feature("knowledge")]

# The repository with its models, and the chunk type with its two helpers.
REPOSITORY_MODULES = {
    "app.features.knowledge.repository",
    "app.features.knowledge.models",
    "app.features.knowledge.constants",
    "app.features.knowledge.text_chunking",
    "app.features.knowledge.text_blocks",
    "app.features.knowledge.german_sentences",
}


def test_source_count_service_reaches_only_modules_of_knowledge() -> None:
    allure.dynamic.story("ARCHITECTURE §5")
    start_module = "app.features.knowledge.source_count_service"

    reached_modules = find_reached_modules(start_module)

    assert reached_modules == {start_module} | REPOSITORY_MODULES


def test_searchable_source_service_never_reaches_the_authorities() -> None:
    allure.dynamic.story("ARCHITECTURE §5")
    start_module = "app.features.knowledge.searchable_source_service"

    reached_modules = find_reached_modules(start_module)

    # The re-crawl interval has an audit entry, so its module needs `admin`,
    # and `admin` needs no other feature.
    assert reached_modules == {start_module} | REPOSITORY_MODULES | {
        "app.features.knowledge.application_settings_service",
        "app.features.knowledge.exceptions",
        "app.features.admin.constants",
        "app.features.admin.models",
        "app.features.admin.repository",
        "app.features.admin.service",
    }
