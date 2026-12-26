"""Unit tests: two knowledge modules never reach `authorities` (MEMORY D-218).

`authorities` imports both modules, and other knowledge services import
`authorities`. The tests read the import lines of the files. They do not look at
the loaded modules, because other tests have loaded every feature already.
"""

import ast
from pathlib import Path

import allure

import app

pytestmark = [allure.feature("knowledge")]

APP_FOLDER = Path(app.__file__).parent
FEATURES_MODULE_PREFIX = "app.features."


def _find_module_file(module_name: str) -> Path:
    # `app.features.knowledge.models` becomes `<app folder>/features/…/models.py`.
    return APP_FOLDER.joinpath(*module_name.split(".")[1:]).with_suffix(".py")


def _read_imported_feature_modules(module_name: str) -> set[str]:
    imported_names: set[str] = set()
    module_text = _find_module_file(module_name).read_text(encoding="utf-8")
    for node in ast.walk(ast.parse(module_text)):
        if isinstance(node, ast.Import):
            imported_names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module is not None:
            # `from package import module` names the module only at the end.
            imported_names.add(node.module)
            imported_names.update(f"{node.module}.{alias.name}" for alias in node.names)
    return {
        imported_name
        for imported_name in imported_names
        if imported_name.startswith(FEATURES_MODULE_PREFIX)
        and _find_module_file(imported_name).is_file()
    }


# The repository with its models, and the chunk type with its two helpers.
REPOSITORY_MODULES = {
    "app.features.knowledge.repository",
    "app.features.knowledge.models",
    "app.features.knowledge.constants",
    "app.features.knowledge.text_chunking",
    "app.features.knowledge.text_blocks",
    "app.features.knowledge.german_sentences",
}


def _find_reached_modules(start_module: str) -> set[str]:
    # Follow the imports from file to file.
    reached_modules = {start_module}
    waiting_modules = [start_module]
    while waiting_modules:
        new_modules = (
            _read_imported_feature_modules(waiting_modules.pop()) - reached_modules
        )
        reached_modules |= new_modules
        waiting_modules.extend(new_modules)
    return reached_modules


def test_source_count_service_reaches_only_modules_of_knowledge() -> None:
    allure.dynamic.story("ARCHITECTURE §5")
    start_module = "app.features.knowledge.source_count_service"

    reached_modules = _find_reached_modules(start_module)

    assert reached_modules == {start_module} | REPOSITORY_MODULES


def test_searchable_source_service_never_reaches_the_authorities() -> None:
    allure.dynamic.story("ARCHITECTURE §5")
    start_module = "app.features.knowledge.searchable_source_service"

    reached_modules = _find_reached_modules(start_module)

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
