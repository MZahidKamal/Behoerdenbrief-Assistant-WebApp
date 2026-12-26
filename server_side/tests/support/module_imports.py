"""Find out which feature modules a module reaches through its imports.

The helpers read the import lines of the files. They do not look at the loaded
modules, because other tests have loaded every feature already.
"""

import ast
from pathlib import Path
from typing import Final

import app

APP_FOLDER: Final = Path(app.__file__).parent
FEATURES_MODULE_PREFIX: Final = "app.features."


def find_reached_modules(start_module: str) -> set[str]:
    """Follow the imports from file to file.

    Args:
        start_module: The full name of a module, such as
            `app.features.knowledge.models`.

    Returns:
        The names of all reached feature modules, with the start module.
    """
    reached_modules = {start_module}
    waiting_modules = [start_module]
    while waiting_modules:
        new_modules = (
            _read_imported_feature_modules(waiting_modules.pop()) - reached_modules
        )
        reached_modules |= new_modules
        waiting_modules.extend(new_modules)
    return reached_modules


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
