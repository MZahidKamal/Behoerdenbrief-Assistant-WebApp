"""Unit test: counting sources never imports another feature (MEMORY D-218).

`authorities` imports this module, and other knowledge services will import
`authorities`. The test reads the import lines of the files. It does not look at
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


def test_source_count_service_reaches_only_modules_of_knowledge() -> None:
    allure.dynamic.story("ARCHITECTURE §5")

    # Arrange
    start_module = "app.features.knowledge.source_count_service"
    reached_modules = {start_module}
    waiting_modules = [start_module]

    # Act: follow the imports from file to file.
    while waiting_modules:
        new_modules = (
            _read_imported_feature_modules(waiting_modules.pop()) - reached_modules
        )
        reached_modules |= new_modules
        waiting_modules.extend(new_modules)

    # Assert: the walk found the repository with its models and the chunk type
    # with its two helpers, and nothing else.
    assert reached_modules == {
        start_module,
        "app.features.knowledge.repository",
        "app.features.knowledge.models",
        "app.features.knowledge.constants",
        "app.features.knowledge.text_chunking",
        "app.features.knowledge.text_blocks",
        "app.features.knowledge.german_sentences",
    }
