"""A simulated Supabase Storage behind a mock transport, for tests.

It answers like the Storage API v1.98.8 (MEMORY D-212): most errors have the
HTTP status 400, and the real status and an error code are in the JSON body.
"""

import json
from datetime import UTC, datetime

import httpx

from app.integrations.storage.base import STORAGE_BUCKET_RULES, StorageBucket

OBJECT_PATH = "/storage/v1/object/"
LIST_PATH = "/storage/v1/object/list-v2/"
AUTHENTICATED_PREFIX = "authenticated/"


def build_storage_error_answer(
    reported_status: int, code: str, error: str, *, http_status: int = 400
) -> httpx.Response:
    """Build an error answer in the form of the Storage API.

    Args:
        reported_status: The real status, only in the body.
        code: The error code, for example `NoSuchKey`.
        error: The older error name, for example `not_found`.
        http_status: The status of the HTTP answer.

    Returns:
        The answer. Its message repeats a path, as `InvalidKey` really does.
    """
    return httpx.Response(
        http_status,
        json={
            "statusCode": str(reported_status),
            "code": code,
            "error": error,
            "message": "Invented message about user-folder/secret-name",
        },
    )


class SimulatedSupabaseStorage:
    """The Storage API with its files in memory.

    Attributes:
        files: The stored bytes of every file by bucket and path.
        is_unavailable: When `True`, every answer is `503`.
        is_refusing_requests: When `True`, every key is refused.
        requests: Every request that came in, in order.
        creation_times: When a file was stored, by its path. A file without an
            entry is new.
        largest_page_size: The most files in one answer of a list request. The
            real number is 1000; a test makes it small to see several pages.
    """

    def __init__(self, secret_key: str) -> None:
        self.files: dict[tuple[StorageBucket, str], bytes] = {}
        self.creation_times: dict[str, datetime] = {}
        self.largest_page_size = 1000
        self.is_unavailable = False
        self.is_refusing_requests = False
        self.requests: list[httpx.Request] = []
        self._secret_key = secret_key

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        """Answer one request like the Storage API.

        Args:
            request: The request of the adapter.

        Returns:
            The answer of the simulated storage.
        """
        self.requests.append(request)
        if self.is_unavailable:
            return httpx.Response(503, text="upstream is down")
        if (
            self.is_refusing_requests
            or request.headers.get("apikey") != self._secret_key
        ):
            return build_storage_error_answer(403, "AccessDenied", "Unauthorized")

        if request.method == "POST" and request.url.path.startswith(LIST_PATH):
            return self._list_page(request)

        # The rest of the address is `<bucket>/<path>`, or only `<bucket>`.
        object_name = request.url.path.removeprefix(OBJECT_PATH)
        if request.method == "GET":
            object_name = object_name.removeprefix(AUTHENTICATED_PREFIX)
        bucket_name, _, storage_path = object_name.partition("/")
        bucket = StorageBucket(bucket_name)
        if request.method == "POST":
            return self._upload(request, bucket, storage_path)
        if request.method == "GET":
            return self._download(bucket, storage_path)
        return self._delete(request, bucket)

    def _list_page(self, request: httpx.Request) -> httpx.Response:
        # Measured against the local Storage API on 2026-12-26: full paths in
        # their order, a silent cut to the largest page, and a cursor only when
        # there is more. The next page starts after the name in the cursor.
        bucket_name = request.url.path.removeprefix(LIST_PATH)
        options = json.loads(request.content)
        last_path = options.get("cursor", "")
        waiting_paths = [
            storage_path
            for bucket, storage_path in sorted(self.files)
            if bucket == bucket_name and storage_path > last_path
        ]
        page_size = min(options.get("limit", 1000), self.largest_page_size)
        page_paths = waiting_paths[:page_size]
        has_next = len(waiting_paths) > page_size
        answer: dict[str, object] = {
            "folders": [],
            "objects": [
                {
                    "name": storage_path,
                    "id": "invented-id",
                    "created_at": self.creation_times.get(
                        storage_path, datetime.now(UTC)
                    )
                    .isoformat(timespec="milliseconds")
                    .replace("+00:00", "Z"),
                    "metadata": {"size": 1},
                }
                for storage_path in page_paths
            ],
            "hasNext": has_next,
        }
        if has_next:
            answer["nextCursor"] = page_paths[-1]
        return httpx.Response(200, json=answer)

    def _upload(
        self, request: httpx.Request, bucket: StorageBucket, storage_path: str
    ) -> httpx.Response:
        bucket_rules = STORAGE_BUCKET_RULES[bucket]
        if request.headers.get("content-type") != bucket_rules.content_type:
            return build_storage_error_answer(
                415, "InvalidMimeType", "invalid_mime_type"
            )
        if len(request.content) > bucket_rules.max_file_bytes:
            return build_storage_error_answer(
                413, "EntityTooLarge", "Payload too large"
            )
        may_overwrite = request.headers.get("x-upsert") == "true"
        if (bucket, storage_path) in self.files and not may_overwrite:
            return build_storage_error_answer(409, "KeyAlreadyExists", "Duplicate")
        self.files[bucket, storage_path] = request.content
        return httpx.Response(200, json={"Key": f"{bucket}/{storage_path}"})

    def _download(self, bucket: StorageBucket, storage_path: str) -> httpx.Response:
        file_content = self.files.get((bucket, storage_path))
        if file_content is None:
            return build_storage_error_answer(404, "NoSuchKey", "not_found")
        return httpx.Response(200, content=file_content)

    def _delete(self, request: httpx.Request, bucket: StorageBucket) -> httpx.Response:
        # The answer lists only the files that were really there.
        deleted_files = [
            {"name": storage_path}
            for storage_path in json.loads(request.content)["prefixes"]
            if self.files.pop((bucket, storage_path), None) is not None
        ]
        return httpx.Response(200, json=deleted_files)
