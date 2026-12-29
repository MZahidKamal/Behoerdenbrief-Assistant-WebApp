"""Factories for `data_exports` rows with invented data (RULES §10.2)."""

from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from app.features.users.constants import DataExportErrorCode, DataExportStatus
from app.features.users.models import DataExport, DataExportFile


def build_data_export_column_values(
    user_id: UUID,
    export_status: str = DataExportStatus.QUEUED,
    **column_values: object,
) -> dict[str, object]:
    """Build the column values of a new export with invented data.

    Args:
        user_id: The account that owns the export. The row must exist.
        export_status: The state. The end time and the error code fit it.
        **column_values: Columns to set instead of the invented values.

    Returns:
        The values of all columns that have no database default.
    """
    has_end_time = export_status in (DataExportStatus.READY, DataExportStatus.EXPIRED)
    is_failed = export_status == DataExportStatus.FAILED
    invented_column_values: dict[str, object] = {
        "user_id": user_id,
        "export_status": export_status,
        "expires_at": datetime.now(UTC) + timedelta(days=7) if has_end_time else None,
        "error_code": DataExportErrorCode.INTERNAL_ERROR if is_failed else None,
    }
    return invented_column_values | column_values


def build_data_export(
    user_id: UUID,
    export_status: str = DataExportStatus.QUEUED,
    **column_values: object,
) -> DataExport:
    """Build a new, unsaved `DataExport` with invented data.

    Args:
        user_id: The account that owns the export. The row must exist.
        export_status: The state. The end time and the error code fit it.
        **column_values: Columns to set instead of the invented values.

    Returns:
        The export. Add it to a session to save it.
    """
    return DataExport(
        **build_data_export_column_values(user_id, export_status, **column_values)
    )


def build_data_export_file_column_values(
    data_export_id: UUID, part_number: int = 1, **column_values: object
) -> dict[str, object]:
    """Build the column values of a new file of an export with invented data.

    Args:
        data_export_id: The export. The row must exist.
        part_number: The number of the ZIP file, from 1.
        **column_values: Columns to set instead of the invented values.

    Returns:
        The values of all columns that have no database default.
    """
    invented_column_values: dict[str, object] = {
        "data_export_id": data_export_id,
        "part_number": part_number,
        # Two rows never share a file.
        "storage_path": f"{uuid4()}/{uuid4()}",
        "size_bytes": 1234,
    }
    return invented_column_values | column_values


def build_data_export_file(
    data_export_id: UUID, part_number: int = 1, **column_values: object
) -> DataExportFile:
    """Build a new, unsaved `DataExportFile` with invented data.

    Args:
        data_export_id: The export. The row must exist.
        part_number: The number of the ZIP file, from 1.
        **column_values: Columns to set instead of the invented values.

    Returns:
        The file row. Add it to a session to save it.
    """
    return DataExportFile(
        **build_data_export_file_column_values(
            data_export_id, part_number, **column_values
        )
    )
