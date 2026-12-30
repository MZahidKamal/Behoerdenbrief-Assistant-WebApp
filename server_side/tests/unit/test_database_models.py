"""Unit tests: the server and the worker know every table (DATA_MODEL §10).

A foreign key names its target table only as a text. SQLAlchemy looks for the
table when it saves the first row, so a process that did not load all models
fails only then.
"""

import json
import subprocess
import sys
from pathlib import Path
from types import ModuleType

import allure
import pytest

from app import database_models

# Allure groups the results by feature. The models belong to all features.
pytestmark = [allure.feature("server")]

DATABASE_MODELS_STORY = "DATA_MODEL §10"

# The program loads one module and nothing else. Then it prints the tables that
# it knows, and the foreign keys whose target table is missing.
TABLE_REPORT_PROGRAM = """
import importlib
import json
import sys

importlib.import_module(sys.argv[1])

from app.core.database import Base

print(
    json.dumps(
        {
            "table_names": sorted(Base.metadata.tables),
            "foreign_keys_without_table": sorted(
                f"{table.name}: {foreign_key.target_fullname}"
                for table in Base.metadata.tables.values()
                for foreign_key in table.foreign_keys
                if foreign_key.target_fullname.split(".")[0]
                not in Base.metadata.tables
            ),
        }
    )
)
"""


def _read_table_report(module_name: str) -> dict[str, list[str]]:
    # A new process, because in this one other tests have loaded all models.
    result = subprocess.run(  # noqa: S603  (a fixed program of this file)
        [sys.executable, "-c", TABLE_REPORT_PROGRAM, module_name],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    # The start of the app can write log lines, so only the last line counts.
    table_report: dict[str, list[str]] = json.loads(result.stdout.splitlines()[-1])
    return table_report


@pytest.mark.parametrize(
    "module_name",
    ["app.worker.celery_app", "app.main", "app.mcp_server.local_command"],
)
def test_start_module_alone_knows_all_tables(module_name: str) -> None:
    allure.dynamic.story(DATABASE_MODELS_STORY)

    # Arrange
    all_table_names = _read_table_report("app.database_models")["table_names"]
    assert "knowledge_sources" in all_table_names

    # Act
    table_report = _read_table_report(module_name)

    # Assert
    assert table_report["table_names"] == all_table_names
    assert table_report["foreign_keys_without_table"] == []


def test_database_models_imports_the_models_of_every_feature() -> None:
    allure.dynamic.story(DATABASE_MODELS_STORY)

    # Arrange
    app_folder = Path(__file__).parents[2] / "app"
    assert app_folder.is_dir()

    # Act
    feature_module_names = {
        f"app.features.{path.parent.name}.models"
        for path in app_folder.glob("features/*/models.py")
    }
    imported_module_names = {
        value.__name__
        for value in vars(database_models).values()
        if isinstance(value, ModuleType)
    }

    # Assert
    assert imported_module_names == feature_module_names
