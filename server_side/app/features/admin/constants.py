"""Fixed values of the `admin` feature (DATA_MODEL §3.10, §10).

The values match the CHECK constraint of the table `admin_audit_logs`. A test
compares them with the database
(`tests/integration/features/admin/test_admin_audit_logs_table.py`).
"""

from enum import StrEnum


class AdminAuditActionType(StrEnum):
    """What an admin did, as written to `admin_audit_logs` (DATA_MODEL §3.10)."""

    CREATE = "create"
    UPDATE = "update"
    DELETE = "delete"
    VIEW = "view"
