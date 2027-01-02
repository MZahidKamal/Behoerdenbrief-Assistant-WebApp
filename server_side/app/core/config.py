"""Read the app settings from environment variables.

Every part of the app reads its settings only through this module (RULES §4.1).
The values come from environment variables or from the local `server_side/.env`
file (ARCHITECTURE §11). Values are never written in the code.
"""

import base64
import binascii
import json
import re
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import SplitResult, urlsplit

from pydantic import (
    Field,
    HttpUrl,
    SecretBytes,
    SecretStr,
    ValidationError,
    ValidationInfo,
    field_validator,
)
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

from app.core.client_ip_address import RATE_LIMIT_IP_HASH_KEY_LENGTH_IN_BYTES
from app.core.encryption import (
    CASE_REFERENCE_HASH_KEY_LENGTH_IN_BYTES,
    IDENTITY_HASH_KEY_LENGTH_IN_BYTES,
    KEY_LENGTH_IN_BYTES,
    LARGEST_KEY_VERSION,
    REACTIVATION_CODE_HASH_KEY_LENGTH_IN_BYTES,
    SMALLEST_KEY_VERSION,
)
from app.integrations.email.addresses import is_single_email_address
from app.integrations.llm.prompt_files import (
    PromptFileInvalidError,
    PromptStep,
    load_prompt_file,
)
from app.integrations.web_push.key_encoding import decode_public_key
from app.integrations.web_push.vapid import (
    is_vapid_key_pair,
    is_vapid_subject,
    load_vapid_private_key,
)

# The local `.env` file sits in `server_side/`, two folders above this file.
# We use a full path, so the file is found from any working directory.
DEFAULT_ENVIRONMENT_FILE = Path(__file__).resolve().parents[2] / ".env"

# The tests empty their Redis database before each test. A Redis server has
# the databases 0 to 15, and database 0 is the one the app uses locally. So the
# test database must be 1 to 15. The test code checks this again before it
# empties anything.
ALLOWED_TEST_REDIS_DATABASE_NUMBERS = range(1, 16)

# The port Redis uses when a URL names none.
DEFAULT_REDIS_PORT = 6379

# The Redis databases the app uses: the rate limit counters, the Celery task
# queue and the Celery task results. The test database must be none of them,
# because the tests empty it.
REDIS_URL_FIELD_NAMES_IN_USE = (
    "redis_url",
    "task_queue_redis_url",
    "task_result_redis_url",
)

# Supabase API keys start with a prefix that tells their kind (MEMORY D-052).
# A legacy `service_role` or `anon` key is a JWT and has no such prefix.
SUPABASE_SECRET_KEY_PREFIX = "sb_secret_"  # noqa: S105  (a key prefix, not a key)
SUPABASE_PUBLISHABLE_KEY_PREFIX = "sb_publishable_"

# Letters are processed only in the EU (SECURITY §9.2). `eu` is the group of all
# EU regions; the others are Belgium, Frankfurt and the Netherlands. `global` can
# be any country. London (`europe-west2`) and Zurich (`europe-west6`) are not in
# the EU, although their names look like it.
ALLOWED_GOOGLE_CLOUD_LOCATIONS = ("eu", "europe-west1", "europe-west3", "europe-west4")

# What the key file of a service account must have, or no access token can be
# created with it.
GOOGLE_CLOUD_CREDENTIALS_TYPE = "service_account"
NEEDED_GOOGLE_CLOUD_CREDENTIALS_FIELDS = ("private_key", "client_email", "token_uri")

# The address of a Sentry project in the EU region (MEMORY K-10). A project in
# another region would take the error reports out of the EU, so it is refused.
SENTRY_DSN_PATTERN = re.compile(
    r"https://[0-9a-f]{32}@o[0-9]+\.ingest\.de\.sentry\.io/[0-9]+"
)

# A commit id of Git, short or complete.
GIT_COMMIT_PATTERN = re.compile(r"[0-9a-f]{7,40}")

# Only a secret or a restricted key of the test mode of Stripe, in every
# environment, also in production: no real money moves (MEMORY D-280). Change this
# line before a public launch.
STRIPE_SECRET_KEY_PATTERN = re.compile(r"(?:sk|rk)_test_[A-Za-z0-9]{10,}")

# The secret that signs the events. Its form does not show the mode, so the route
# refuses the events of the live mode itself.
STRIPE_WEBHOOK_SECRET_PATTERN = re.compile(r"whsec_[A-Za-z0-9+/=]{10,}")


class InvalidSettingsError(Exception):
    """A setting is missing or has a wrong value.

    The app cannot start safely without correct settings, so this error stops it.
    The message names only the variables, never their values, because a value
    can be a secret (SECURITY §13).
    """


def _has_valid_port(address_parts: SplitResult) -> bool:
    """Check the port of a web address that `urlsplit` has split.

    `urlsplit` does not check the port; only reading `port` does.

    Args:
        address_parts: The parts of the address.

    Returns:
        True when the address has no port, or a port from 1 to 65535.
    """
    try:
        port = address_parts.port
    except ValueError:
        # The port is not a number, or it is larger than 65535.
        return False
    if port is None:
        # `host:` with nothing after the ":" also gives no port.
        return not address_parts.netloc.endswith(":")
    return port >= 1


def _read_redis_address(redis_url: str) -> tuple[str, int, int | None]:
    """Read host, port and database number of a Redis URL.

    Only call this for a URL that `check_redis_url` has already accepted, so
    the port is a valid number.

    Args:
        redis_url: The URL, for example `redis://localhost:6379/15`.

    Returns:
        The host in lower case, the port (6379 when the URL has none) and the
        database number. A URL without a path means database 0. The number is
        `None` when the path is not a plain number.
    """
    parts = urlsplit(redis_url)
    host = (parts.hostname or "").lower()
    port = parts.port or DEFAULT_REDIS_PORT

    # The path `/15` names database 15. No path means the default database 0.
    database_text = parts.path.removeprefix("/")
    if database_text == "":
        return host, port, 0
    if database_text.isascii() and database_text.isdigit():
        return host, port, int(database_text)
    return host, port, None


class Settings(BaseSettings):
    """All settings of the API and the worker.

    Each field reads the environment variable with the same name in upper case.
    For example, `app_env` reads `APP_ENV`.

    Attributes:
        app_env: Where the app runs: `development`, `test` or `production`.
            Required. There is no default, because a wrong guess is dangerous
            (for example, development features in production).
        log_level: The lowest level that is written to the logs. Optional,
            the default is `INFO`.
        frontend_base_url: The address of the web app, for example
            `http://localhost:3000`. Required, because a wrong default would
            send users to wrong links. Used for the `type` link of error
            responses (API_DESIGN §3.1), and later for Stripe and email links.
        cors_allowed_origins: The web addresses whose pages may call the API
            from a browser (SECURITY §12). Required. In the environment it is
            one text with commas, for example
            `http://localhost:3000,https://app.example`. Each entry is
            `http(s)://host[:port]`, without a path and without `*`.
        max_upload_request_mb: The largest request body in megabytes
            (1 MB = 1024 × 1024 bytes). Optional, the default is 30
            (API_DESIGN §1.8). Must be larger than 0.
        database_url: The connection string of the application database, for
            example `postgresql://user:password@host:5432/postgres`. Required.
            Locally it is the `postgres` database of the local Supabase
            (MEMORY D-039). Kept as a secret, because it holds the password.
        test_database_url: The connection string of the test database
            `behoerdenbrief_assistant_webapp_testdb` (ARCHITECTURE §11).
            Optional: only the automated tests use it, never the app.
        encryption_keys: The encryption keys by version (SECURITY §5.2,
            MEMORY D-121). Required. In the environment it is one text like
            `1:<base64 key>,2:<base64 key>`. Versions are 1 to 255, and each
            key is 32 random bytes in base64. Old versions stay here, so old
            values can still be decrypted. Kept as secrets.
        encryption_key_current_version: The key version for new encryption.
            Required. It must be one of the versions in `encryption_keys`.
        identity_hash_key: The secret key for the identity hash (SECURITY
            §5.4, MEMORY D-124). Required. In the environment it is one
            base64 text of 32 random bytes, without versions. It must not be
            equal to any encryption key. The key is permanent: it is changed
            only if it leaked. Kept as a secret.
        supabase_url: The address of the Supabase project, for example
            `http://127.0.0.1:54321` locally. Required. Only a scheme and a
            host with an optional port, without a path. The address of the
            public keys for the token check is built from it (SECURITY §4.3,
            MEMORY D-053).
        supabase_jwt_issuer: The exact `iss` value of the Supabase access
            tokens, for example `http://127.0.0.1:54321/auth/v1` locally.
            Required. It is its own setting, because inside Docker the API
            reaches Supabase at another address than the one in the tokens.
        supabase_secret_key: The secret API key of Supabase (`sb_secret_…`)
            for the Auth admin calls (MEMORY D-052). Required. Only the
            backend has it, and it sends it only in the `apikey` header. It
            must start with `sb_secret_`. Kept as a secret.
        supabase_publishable_key: The publishable API key of Supabase
            (`sb_publishable_…`) for the public Auth calls: sign-up, code
            check, new code, reset email and logout (MEMORY D-173). Required.
            It must start with `sb_publishable_`. It is not a secret, but it
            is kept like one, so no log line shows any API key.
        redis_url: The connection string of Redis, for example
            `redis://127.0.0.1:6379/0` locally. Required. It counts the
            requests for the rate limits (SECURITY §11). Only `redis://` or
            `rediss://` (Redis with TLS). Kept as a secret, because the
            production address can hold the password (SECURITY §12, §13).
        task_queue_redis_url: The connection string of the Redis database
            that carries the Celery tasks (the broker), for example
            `redis://127.0.0.1:6379/1` locally. Required. The same form rules
            as `redis_url`. Kept as a secret, because the production address
            can hold the password. The name has no `CELERY_` prefix, because
            Celery reads its own variables first and would skip this check
            (see `create_celery_app` in `app/worker/celery_app.py`).
        task_result_redis_url: The connection string of the Redis database
            that keeps the Celery task results (the result backend), for
            example `redis://127.0.0.1:6379/2` locally. Required. The same
            rules as `task_queue_redis_url`.
        test_redis_url: The connection string of the Redis database for the
            automated tests, for example `redis://127.0.0.1:6379/15`. Optional:
            only the tests use it, never the app. The tests empty this
            database before each test, so the path must be a database from 1
            to 15 (never 0), without a query. It must also name another
            database than `redis_url`, `task_queue_redis_url` and
            `task_result_redis_url` (not the same host, port and database).
        rate_limit_per_minute_ip: Requests per IP address per minute, for
            every request except `/health` and CORS preflights (SECURITY
            §11). Optional, the default is 120. Must be larger than 0.
        rate_limit_per_minute_user: Requests per logged-in user per minute
            (SECURITY §11). Optional, the default is 60. Must be larger
            than 0.
        rate_limit_authentication_per_15_minutes_ip: Registration, code,
            password reset and reactivation requests per IP address in 15
            minutes (SECURITY §11). Optional, the default is 10. Must be
            larger than 0.
        rate_limit_verification_code_per_15_minutes_email: Signup code
            checks per email in 15 minutes, counted over all IP addresses
            (SECURITY §11, MEMORY D-191). Optional, the default is 5. Must
            be larger than 0.
        rate_limit_verification_code_resend_per_15_minutes_email: Requests
            for a new signup code per email in 15 minutes, counted over all
            IP addresses (SECURITY §11, MEMORY D-192). Optional, the default
            is 3. Must be larger than 0.
        rate_limit_password_reset_per_15_minutes_email: Password reset
            requests per email in 15 minutes, counted over all IP addresses
            (SECURITY §11, MEMORY D-193). Optional, the default is 3. Must be
            larger than 0.
        rate_limit_uploads_per_hour_user: Letter uploads per user per hour
            (SECURITY §11). Optional, the default is 20. Must be larger
            than 0.
        rate_limit_chat_per_minute_user: Chat messages per user per minute
            (SECURITY §11). Optional, the default is 10. Must be larger
            than 0.
        rate_limit_exports_per_day_user: Data export requests per user per
            day (SECURITY §11). Optional, the default is 3. Must be larger
            than 0.
        rate_limit_mcp_per_minute_token: MCP requests per access token per
            minute (SECURITY §10a.2, §11). Optional, the default is 30. Must
            be larger than 0.
        rate_limit_mcp_per_day_token: MCP requests per access token per day,
            from 00:00 UTC (SECURITY §10a.2, §11). Optional, the default is
            1,000. Must be larger than 0.
        data_export_retention_days: How many days a user can download a
            finished data export (SECURITY §16.4). Optional, the default is 7.
            From 1 to 30.
        identity_data_retention_years_after_invoice: How many full years the
            identity data of a deleted account stays after the year of its
            newest invoice (SECURITY §16.4). Optional, the default is 8, the
            legal period of invoices. From 8 to 20.
        identity_data_retention_days_after_deletion: How many days this data
            stays at least after the deletion (SECURITY §16.4). Optional, the
            default is 90. From 1 to 365.
        trusted_proxy_count: How many proxies in front of the API add an
            entry to `X-Forwarded-For` (SECURITY §11, MEMORY D-181).
            Optional, the default is 0: the address of the direct
            connection is used and the header is ignored. Must be 0 or
            larger. The value for Render is set after open check K-54.
        rate_limit_ip_hash_key: The secret key that turns an IP address,
            or an email with the prefix `email:`, into the identifier of a
            rate limit counter (HMAC), so Redis never holds an IP address
            or an email (SECURITY §11, MEMORY D-181, D-191).
            Required. In the environment it is one base64 text of 32 random
            bytes. It must not be equal to `identity_hash_key` or to any
            encryption key. Kept as a secret.
        reactivation_code_hash_key: The secret key for the HMAC of a
            reactivation code, so the database never holds a code (SECURITY
            §5.5, MEMORY D-196). Required. In the environment it is one
            base64 text of 32 random bytes. It must not be equal to
            `identity_hash_key`, `rate_limit_ip_hash_key` or any encryption
            key. Kept as a secret.
        case_reference_hash_key: The secret key for the HMAC that finds a case
            by its reference number, so the database never holds a number that
            can be read (SECURITY §5.6, MEMORY D-382). Required. In the
            environment it is one base64 text of 32 random bytes. It must not
            be equal to another hash key or to any encryption key. Kept as a
            secret.
        malware_scanner_host: The host name of the malware scanner (clamd),
            without a port (SECURITY §8, MEMORY D-214). Optional, the default
            is `clamav`, the name of the service in `docker-compose.yml`.
        malware_scanner_port: The TCP port of the malware scanner. Optional,
            the default is 3310, the usual port of clamd. Must be a port from
            1 to 65535.
        crawler_user_agent: The name that the crawler sends to a web site.
            Optional, the default is `Behoerdenbrief-Assistant/1.0`. It starts
            with the product name (letters, `_` and `-`), then a version and a
            comment may follow. The rules of a robots.txt are found by the
            product name (RAG §4).
        crawler_timeout_seconds: How long one request of the crawler may take
            with its redirects, without the pauses between requests. Optional,
            the default is 20. Must be larger than 0.
        llm_provider: The provider of the AI models: `vertex_gemini` or `fake`
            (RAG §11). Optional for now, so the app starts without it;
            `build_llm_client` needs it. `fake` is refused in production.
        llm_model_vision: The model that reads the pages of a letter.
            Optional for now, like `llm_provider`.
        llm_model_text: The model for every other step. Optional for now,
            like `llm_provider`.
        llm_fallback_provider: The provider that is asked when the first one
            fails (RAG §8.1). Optional, but only together with the next two:
            all three are set or none. Without them there is no fallback.
            `fake` is refused in production.
        llm_fallback_model_vision: The fallback model that reads the pages.
        llm_fallback_model_text: The fallback model for every other step.
        llm_timeout_seconds: How long one model call may take. Optional, the
            default is 180. Must be larger than 0. All calls of one step
            together may take twice as long.
        llm_max_tool_rounds: In how many rounds of a tool-calling loop the
            model may ask for tools. After them it must answer (ARCHITECTURE
            §7.11). Optional, the default is 5. From 1 to 5.
        google_cloud_project: The id of the Google Cloud project that runs the
            AI models. Needed only with the provider `vertex_gemini`. It is no
            password, but it is kept like one, so no log line shows it.
        google_cloud_location: Where the text models run. Needed only with
            `vertex_gemini`. Only a place inside the EU
            (`ALLOWED_GOOGLE_CLOUD_LOCATIONS`), never `global` (SECURITY §9.2).
        google_cloud_credentials_json: The key file of the service account, as
            one JSON text (SECURITY §13). Needed only with `vertex_gemini`.
            Kept as a secret.
        embedding_model: The model that turns texts into vectors (RAG §2).
            Optional, the default is `gemini-embedding-001`. After a change,
            every knowledge source must be indexed again.
        embedding_location: Where the embedding model runs. Optional, the
            default is `europe-west4`. The same places are allowed as for
            `google_cloud_location`.
        chunk_max_tokens: The largest size of a chunk, its overlap included
            (RAG §5.2). Optional, the default is 800. At most 1,900.
        chunk_target_tokens: The size at which a chunk is full. Optional, the
            default is 500. Must not be larger than `chunk_max_tokens`.
        chunk_overlap_tokens: How much of the chunk before is repeated at
            most. Optional, the default is 75. Must be smaller than
            `chunk_target_tokens`; 0 turns the overlap off.
        retrieval_top_k: How many chunks the search for a letter gives (RAG
            §6.1). Optional, the default is 6. From 1 to 50.
        retrieval_candidates_per_method: How many chunks each query gets from
            each of the two searches. Optional, the default is 20. Must not be
            smaller than `retrieval_top_k`, and at most 200.
        rrf_k: The constant of the fusion. A larger value makes the first
            places less important. Optional, the default is 60. From 1 to 1000.
        retrieval_min_similarity: Below this similarity of the best chunk, the
            search is weak. Optional, the default is 0.50. From 0 to 1.
        tool_search_results_limit: How many chunks the tool
            `search_official_sources` gives at most (RAG §6.3). Optional, the
            default is 4. From 1 to 20.
        prompt_version_letter_reading: The version of the prompt file for the
            letter reading (RAG §7.1). Optional, the default is 1. The app
            starts only when the file `letter_reading_v<number>.md` exists.
        prompt_version_translation: The same for the translation.
        prompt_version_authority_recognition: The same for the recognition of
            the authority.
        prompt_version_explanation: The same for the explanation.
        prompt_version_reply_preview: The same for the Bengali reply preview.
        prompt_version_reply_chat_answer: The same for the reply chat.
        prompt_version_explanation_chat: The same for the letter chat.
        prompt_version_german_letter: The same for the German letter.
        prompt_version_mcp_explain_official_topic: The same for the prompt that
            the MCP server offers to its clients (RAG §7.10).
        reply_chat_history_messages: How many earlier messages of a chat the
            model reads (RAG §7.3). Optional, the default is 10. From 1 to 50.
        letter_usage_limit_units: How much AI work one letter may use before
            its chats close, in input tokens + 5 x output tokens (ARCHITECTURE
            §7.11). Optional, the default is 1,500,000. Larger than 0.
        letter_usage_assumed_units_per_unclear_call: What a model call without
            complete counts has used at least, in the same unit. Optional, the
            default is 50,000. Larger than 0.
        vapid_public_key: The public key of our server for Web Push, as
            base64url (ARCHITECTURE §7.5). Optional, but only together with the
            next two: all three are set or none. Without them push is off. The
            frontend needs the same key as `NEXT_PUBLIC_VAPID_PUBLIC_KEY`. The
            command `create_vapid_keys` makes a pair.
        vapid_private_key: The private key of the pair. Kept as a secret.
        vapid_subject: The contact for the push services: `mailto:` with an
            email address, or an `https://` address.
        mailjet_api_key: The public half of the Mailjet login. Optional, but
            only together with the next two: all three are set or none. Without
            them no email is sent. Kept as a secret.
        mailjet_api_secret: The secret half of the Mailjet login.
        email_sender_address: The address that sends our emails, without a
            name. Mailjet must have confirmed it. Kept as a secret.
        stripe_secret_key: The key for the payments (SECURITY §14). Optional:
            without it payments are off. Only a key of the test mode is allowed.
            Kept as a secret.
        stripe_webhook_secret: The secret that signs the events of Stripe
            (SECURITY §14). Optional: without it nobody can start a payment,
            because nobody would hear of it. Kept as a secret.
        sentry_dsn: The address of the Sentry project for the error reports of
            the API and the worker (SECURITY §15). Optional: when it is missing
            or has only spaces, no report is ever sent. Only a project in the
            EU region of Sentry is allowed. Kept as a secret.
        render_git_commit: The commit that is running. The host Render sets
            this variable itself. Optional: a value that is no commit id counts
            as missing, because it only names the release in an error report.
    """

    model_config = SettingsConfigDict(
        env_file_encoding="utf-8",
        # An empty value (`APP_ENV=`) counts as missing. So a copied
        # `.env.example` with empty values gives a clear "missing" error.
        env_ignore_empty=True,
        # Other variables in the environment or in `.env` are not ours to check.
        extra="ignore",
        # Error messages must never show input values. Later settings hold
        # secrets such as encryption keys (SECURITY §13).
        hide_input_in_errors=True,
        # Settings never change while the app runs.
        frozen=True,
    )

    app_env: Literal["development", "test", "production"]
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"
    frontend_base_url: HttpUrl
    # `NoDecode`: pydantic-settings would read a list as JSON. We want a
    # simple text with commas instead, so the validator below splits it.
    cors_allowed_origins: Annotated[tuple[str, ...], NoDecode]
    max_upload_request_mb: int = Field(default=30, gt=0)
    # `SecretStr` shows `**********` when printed, so a log line or an error
    # can never show the database password (SECURITY §13).
    database_url: SecretStr
    test_database_url: SecretStr | None = None
    # `NoDecode`: like `cors_allowed_origins`, our own validator reads the
    # text. `SecretBytes` shows `**********` when printed (SECURITY §13).
    encryption_keys: Annotated[dict[int, SecretBytes], NoDecode]
    encryption_key_current_version: int
    # Only one key, without versions: purged identities keep only their hash,
    # so a new key could never replace this one (MEMORY D-124).
    identity_hash_key: SecretBytes
    # The public keys for the token check are at this address plus
    # `/auth/v1/.well-known/jwks.json` (SECURITY §4.3).
    supabase_url: HttpUrl
    # Compared exactly with the `iss` claim of a token, so it stays a text.
    supabase_jwt_issuer: str
    # `SecretStr` shows `**********` when printed (SECURITY §13).
    supabase_secret_key: SecretStr
    supabase_publishable_key: SecretStr
    # `SecretStr`: the production address can hold the Redis password, so a
    # log line or an error must never show it (SECURITY §13).
    redis_url: SecretStr
    # The task queue and the task results have their own Redis databases, so
    # their keys stay apart from the rate limit counters. These fields come
    # before `test_redis_url`, so its check can compare it with them.
    task_queue_redis_url: SecretStr
    task_result_redis_url: SecretStr
    test_redis_url: SecretStr | None = None
    # The values of SECURITY §11. The window of each limit and its rule for
    # a Redis outage are fixed in code (`core/rate_limit_groups.py`).
    rate_limit_per_minute_ip: int = Field(default=120, gt=0)
    rate_limit_per_minute_user: int = Field(default=60, gt=0)
    rate_limit_authentication_per_15_minutes_ip: int = Field(default=10, gt=0)
    rate_limit_verification_code_per_15_minutes_email: int = Field(default=5, gt=0)
    rate_limit_verification_code_resend_per_15_minutes_email: int = Field(
        default=3, gt=0
    )
    rate_limit_password_reset_per_15_minutes_email: int = Field(default=3, gt=0)
    rate_limit_uploads_per_hour_user: int = Field(default=20, gt=0)
    rate_limit_chat_per_minute_user: int = Field(default=10, gt=0)
    rate_limit_exports_per_day_user: int = Field(default=3, gt=0)
    rate_limit_mcp_per_minute_token: int = Field(default=30, gt=0)
    rate_limit_mcp_per_day_token: int = Field(default=1000, gt=0)
    # At most 30 days: an export is a second copy of all data (SECURITY §16.4).
    data_export_retention_days: int = Field(default=7, gt=0, le=30)
    # The law asks for 8 years, so a smaller number must never start the app.
    identity_data_retention_years_after_invoice: int = Field(default=8, ge=8, le=20)
    identity_data_retention_days_after_deletion: int = Field(default=90, ge=1, le=365)
    # 0 means: trust no `X-Forwarded-For` entry at all (MEMORY D-181).
    trusted_proxy_count: int = Field(default=0, ge=0)
    # This field comes after the other keys, so its check can compare it
    # with them. `SecretBytes` shows `**********` when printed (SECURITY §13).
    rate_limit_ip_hash_key: SecretBytes
    # This field comes after the other hash keys, so its check can compare it
    # with all of them (MEMORY D-196).
    reactivation_code_hash_key: SecretBytes
    # This field comes after all other keys, so its check can compare it with
    # every one of them (MEMORY D-382).
    case_reference_hash_key: SecretBytes
    # Only a host name. An address with a scheme or a port would fail at every
    # scan, so it stops the start instead.
    malware_scanner_host: str = Field(default="clamav", pattern=r"^[A-Za-z0-9._-]+$")
    malware_scanner_port: int = Field(default=3310, ge=1, le=65535)
    # The product name comes first, because the robots.txt of a site names
    # crawlers by it. Only ASCII without line breaks fits into a header.
    crawler_user_agent: str = Field(
        default="Behoerdenbrief-Assistant/1.0",
        pattern=r"^[A-Za-z_-]+(/[A-Za-z0-9.]+)?( [ -~]+)?$",
    )
    crawler_timeout_seconds: int = Field(default=20, gt=0)
    # A missing value does not stop the start: only the work that needs a model
    # fails, with a log line that names the setting.
    llm_provider: Literal["vertex_gemini", "fake"] | None = None
    llm_model_vision: str | None = None
    llm_model_text: str | None = None
    # The text model comes last, so its check can see the other two.
    # `validate_default`: it can be missing beside a set value.
    llm_fallback_provider: Literal["vertex_gemini", "fake"] | None = None
    llm_fallback_model_vision: str | None = None
    llm_fallback_model_text: str | None = Field(default=None, validate_default=True)
    # Reading 10 full pages took 36 seconds, and their translation is estimated
    # at 71 (MEMORY D-340). The embedding model uses the same limit.
    llm_timeout_seconds: int = Field(default=180, gt=0)
    # Never more than 5: the largest number of paid calls of one tool-calling
    # loop is counted with it (MEMORY D-343).
    llm_max_tool_rounds: int = Field(default=5, ge=1, le=5)
    # Only the provider `vertex_gemini` needs them, but a wrong value stops the
    # start always. `SecretStr` shows `**********` when printed.
    google_cloud_project: SecretStr | None = None
    google_cloud_location: str | None = None
    google_cloud_credentials_json: SecretStr | None = None
    embedding_model: str = "gemini-embedding-001"
    # The embedding model does not run in the place "eu", so it has its own
    # location (MEMORY D-339).
    embedding_location: str = "europe-west4"
    # The embedding model reads at most 2,048 tokens, and the chunk header needs
    # room too. The maximum comes first, so the other two can be compared with
    # it. `validate_default`: a default can be wrong beside a changed value.
    chunk_max_tokens: int = Field(default=800, gt=0, le=1900)
    chunk_target_tokens: int = Field(default=500, gt=0, validate_default=True)
    chunk_overlap_tokens: int = Field(default=75, ge=0, validate_default=True)
    # The top comes first, so the candidates can be compared with it.
    retrieval_top_k: int = Field(default=6, ge=1, le=50)
    retrieval_candidates_per_method: int = Field(
        default=20, ge=1, le=200, validate_default=True
    )
    rrf_k: int = Field(default=60, ge=1, le=1000)
    # `nan` must be refused: every comparison with it is false, so no search
    # would ever be weak.
    retrieval_min_similarity: float = Field(
        default=0.5, ge=0, le=1, allow_inf_nan=False
    )
    # The model reads every chunk that the tool gives, so each one costs money.
    tool_search_results_limit: int = Field(default=4, ge=1, le=20)
    # `validate_default`: also the file of the default version must exist.
    prompt_version_letter_reading: int = Field(default=1, ge=1, validate_default=True)
    prompt_version_translation: int = Field(default=2, ge=1, validate_default=True)
    prompt_version_authority_recognition: int = Field(
        default=1, ge=1, validate_default=True
    )
    prompt_version_explanation: int = Field(default=2, ge=1, validate_default=True)
    prompt_version_reply_preview: int = Field(default=2, ge=1, validate_default=True)
    # Version 1 does not fit the preview tool. Version 2 has not passed its trial, so
    # the reply chat must not go live before T-354 has passed (MEMORY D-348).
    prompt_version_reply_chat_answer: int = Field(
        default=2, ge=1, validate_default=True
    )
    # No version of this prompt has a trial yet, so the letter chat waits for T-354
    # too (MEMORY K-126).
    prompt_version_explanation_chat: int = Field(default=1, ge=1, validate_default=True)
    prompt_version_german_letter: int = Field(default=2, ge=1, validate_default=True)
    prompt_version_mcp_explain_official_topic: int = Field(
        default=1, ge=1, validate_default=True
    )
    # Every message of the history is paid again with each new question.
    reply_chat_history_messages: int = Field(default=10, ge=1, le=50)
    # Both defaults are estimates until the real cost is measured (T-330). With 0,
    # every chat would be closed, or an unclear call would look free.
    letter_usage_limit_units: int = Field(default=1_500_000, gt=0)
    letter_usage_assumed_units_per_unclear_call: int = Field(default=50_000, gt=0)
    # All three or none. The subject comes last, so its check can see the other
    # two. `validate_default`: it can be missing beside a set value. It is a
    # `SecretStr`, because it can hold an email address.
    vapid_public_key: str | None = None
    vapid_private_key: SecretStr | None = None
    vapid_subject: SecretStr | None = Field(default=None, validate_default=True)
    # All three or none. The address comes last, so its check can see the other
    # two. All are `SecretStr`, so no log line shows a key or the address.
    mailjet_api_key: SecretStr | None = None
    mailjet_api_secret: SecretStr | None = None
    email_sender_address: SecretStr | None = Field(default=None, validate_default=True)
    stripe_secret_key: SecretStr | None = None
    stripe_webhook_secret: SecretStr | None = None
    # `SecretStr` shows `**********` when printed, so no log line shows the DSN.
    sentry_dsn: SecretStr | None = None
    render_git_commit: str | None = None

    @field_validator("cors_allowed_origins", mode="before")
    @classmethod
    def split_cors_allowed_origins(cls, value: object) -> object:
        """Split the comma text into single origins.

        Args:
            value: The raw value, for example
                `"http://localhost:3000, https://app.example"`.

        Returns:
            The origins without spaces and without empty entries, or the value
            unchanged if it is not a text.
        """
        if isinstance(value, str):
            return tuple(
                origin.strip() for origin in value.split(",") if origin.strip()
            )
        return value

    @field_validator("cors_allowed_origins")
    @classmethod
    def check_cors_allowed_origins(cls, origins: tuple[str, ...]) -> tuple[str, ...]:
        """Check that every origin is one exact web address.

        A browser sends its origin as `scheme://host[:port]`. Only an exact
        match gets permission, so a path or a `*` would be a mistake. A `*`
        would even allow every website (SECURITY §12: no wildcard).

        Args:
            origins: The split origins.

        Returns:
            The same origins.

        Raises:
            ValueError: The list is empty, or an origin has a wrong form. The
                message never shows the value.
        """
        # At least one frontend must be allowed, or the web app cannot work.
        if not origins:
            raise ValueError("at least one origin is required")

        # Each origin must be exactly `http(s)://host[:port]`.
        for origin in origins:
            parts = urlsplit(origin)
            has_only_scheme_and_host = (
                parts.scheme in ("http", "https")
                and parts.netloc != ""
                and "@" not in parts.netloc
                and "*" not in origin
                and parts.path == ""
                and parts.query == ""
                and parts.fragment == ""
            )
            if not has_only_scheme_and_host:
                raise ValueError(
                    "each origin must look like https://host or http://host:port, "
                    "without a path and without *"
                )
        return origins

    @field_validator("database_url", "test_database_url")
    @classmethod
    def check_database_url(cls, database_url: SecretStr | None) -> SecretStr | None:
        """Check that a database URL is a full Postgres connection string.

        We accept only the normal form `postgresql://...` that Supabase shows.
        `core/database.py` adds the async driver itself, so `.env` never needs
        to know which driver the code uses.

        Args:
            database_url: The URL as a secret, or `None` when it is not set.

        Returns:
            The same URL.

        Raises:
            ValueError: The URL has a wrong form. The message never shows the
                value, because it holds the password.
        """
        # An optional URL that is not set is fine.
        if database_url is None:
            return None

        # A host and a database name are needed, or the connection fails late
        # with an unclear error.
        parts = urlsplit(database_url.get_secret_value())
        has_postgres_form = (
            parts.scheme == "postgresql"
            and parts.hostname is not None
            and parts.path.strip("/") != ""
        )
        if not has_postgres_form:
            raise ValueError(
                "must look like postgresql://user:password@host:port/database_name"
            )
        return database_url

    @field_validator(
        "redis_url", "task_queue_redis_url", "task_result_redis_url", "test_redis_url"
    )
    @classmethod
    def check_redis_url(cls, redis_url: SecretStr | None) -> SecretStr | None:
        """Check that a Redis URL has the scheme `redis` or `rediss` and a host.

        `rediss` is Redis with TLS. The local Redis has no password and no TLS,
        so both forms are allowed. Production uses TLS where the host offers
        it (SECURITY §12, MEMORY K-13).

        Args:
            redis_url: The URL as a secret, or `None` when it is not set.

        Returns:
            The same URL.

        Raises:
            ValueError: The URL has a wrong form. The message never shows the
                value, because it can hold the password.
        """
        # An optional URL that is not set is fine.
        if redis_url is None:
            return None

        # The port is checked here, so later code can read it safely.
        parts = urlsplit(redis_url.get_secret_value())
        has_redis_form = (
            parts.scheme in ("redis", "rediss")
            and parts.hostname is not None
            and _has_valid_port(parts)
        )
        if not has_redis_form:
            raise ValueError(
                "must look like redis://host:port/0 or rediss://host:port/0"
            )
        return redis_url

    @field_validator("test_redis_url")
    @classmethod
    def check_test_redis_url(
        cls, test_redis_url: SecretStr | None, information: ValidationInfo
    ) -> SecretStr | None:
        """Check that the test Redis URL can never point to a database in use.

        The tests empty this database before each test (`FLUSHDB`). If it were
        database 0, or a database the app uses (`REDIS_URL`,
        `TASK_QUEUE_REDIS_URL` or `TASK_RESULT_REDIS_URL`), they would delete the
        data of the
        development Redis.

        Args:
            test_redis_url: The URL as a secret, or `None` when it is not set.
            information: The fields that Pydantic has already checked. The
                three URLs in use come before this field, so they are there
                when valid.

        Returns:
            The same URL.

        Raises:
            ValueError: The path is not a database from 1 to 15, the URL has a
                query or a fragment, or host, port and database are the same
                as in one of the three URLs in use. The message never shows a
                value.
        """
        if test_redis_url is None:
            return None

        # No path means database 0, so it is refused too. A query is refused,
        # because it could name another database (for example `?db=0`).
        test_url_text = test_redis_url.get_secret_value()
        test_host, test_port, test_database_number = _read_redis_address(test_url_text)
        test_parts = urlsplit(test_url_text)
        has_safe_database = (
            test_database_number in ALLOWED_TEST_REDIS_DATABASE_NUMBERS
            and test_parts.query == ""
            and test_parts.fragment == ""
        )
        if not has_safe_database:
            raise ValueError(
                "must name a Redis database from 1 to 15 in the path, "
                "for example redis://127.0.0.1:6379/15, without a query"
            )

        # The same host, port and database as a URL in use would empty one of
        # the app's own databases. A different password does not make it
        # another database, so only these three parts are compared. If a URL
        # in use is wrong, Pydantic already reports it, and it is not here.
        test_address = (test_host, test_port, test_database_number)
        for field_name in REDIS_URL_FIELD_NAMES_IN_USE:
            url_in_use = information.data.get(field_name)
            if url_in_use is None:
                continue
            if _read_redis_address(url_in_use.get_secret_value()) == test_address:
                setting_name = field_name.upper()
                raise ValueError(
                    f"must not be the same Redis database as {setting_name}"
                )
        return test_redis_url

    @field_validator("encryption_keys", mode="before")
    @classmethod
    def split_encryption_keys(cls, value: object) -> object:
        """Split the text `1:<key>,2:<key>` into versions and decoded keys.

        Args:
            value: The raw value from the environment, or a ready dict.

        Returns:
            The keys as bytes by version, or the value unchanged if it is not
            a text.

        Raises:
            ValueError: An entry has a wrong form, a version appears twice,
                or a key is not valid base64. The message never shows a key.
        """
        if not isinstance(value, str):
            return value

        keys_by_version: dict[int, bytes] = {}
        for raw_entry in value.split(","):
            # Allow spaces around entries and an empty entry after a last comma.
            entry = raw_entry.strip()
            if not entry:
                continue

            # The version is the text before the first ":". Base64 never uses
            # ":", so the rest is the key. Only the digits 0-9 are a version.
            version_text, separator, key_text = entry.partition(":")
            version_text = version_text.strip()
            if not separator or not (version_text.isascii() and version_text.isdigit()):
                raise ValueError("each entry must look like 1:<base64 key>")
            version = int(version_text)

            # Two keys with one version would make old values unreadable.
            if version in keys_by_version:
                raise ValueError("each key version may appear only once")

            # `validate=True` refuses every character that is not base64,
            # instead of skipping it silently.
            try:
                keys_by_version[version] = base64.b64decode(
                    key_text.strip(), validate=True
                )
            except binascii.Error as error:
                raise ValueError("each key must be valid base64") from error
        return keys_by_version

    @field_validator("encryption_keys")
    @classmethod
    def check_encryption_keys(
        cls, keys_by_version: dict[int, SecretBytes]
    ) -> dict[int, SecretBytes]:
        """Check the number of keys, each version and each key length.

        Args:
            keys_by_version: The split keys.

        Returns:
            The same keys.

        Raises:
            ValueError: There is no key, a version is outside 1 to 255, or a
                key is not 32 bytes long. The message never shows a key.
        """
        # Without a key, nothing can be encrypted (MEMORY D-121).
        if not keys_by_version:
            raise ValueError("at least one key is required")

        # The version must fit into 1 byte; 0 is not allowed, so a value of
        # only zero bytes never looks valid (SECURITY §5.2).
        for version, key in keys_by_version.items():
            if not SMALLEST_KEY_VERSION <= version <= LARGEST_KEY_VERSION:
                raise ValueError(
                    f"each key version must be from {SMALLEST_KEY_VERSION} "
                    f"to {LARGEST_KEY_VERSION}"
                )
            if len(key.get_secret_value()) != KEY_LENGTH_IN_BYTES:
                raise ValueError(
                    f"each key must be {KEY_LENGTH_IN_BYTES} bytes long "
                    "after base64 decoding"
                )
        return keys_by_version

    @field_validator("encryption_key_current_version")
    @classmethod
    def check_encryption_key_current_version(
        cls, current_version: int, information: ValidationInfo
    ) -> int:
        """Check that the current version is one of the key versions.

        Args:
            current_version: The version for new encryption.
            information: The fields that Pydantic has already checked. The
                keys come before this field, so they are there when valid.

        Returns:
            The same version.

        Raises:
            ValueError: No key has this version.
        """
        # If the keys themselves are wrong, Pydantic already reports them.
        # One clear error is enough, so this check is skipped then.
        keys_by_version = information.data.get("encryption_keys")
        if keys_by_version is not None and current_version not in keys_by_version:
            raise ValueError("must be one of the versions in ENCRYPTION_KEYS")
        return current_version

    @field_validator(
        "identity_hash_key",
        "rate_limit_ip_hash_key",
        "reactivation_code_hash_key",
        "case_reference_hash_key",
        mode="before",
    )
    @classmethod
    def decode_hash_key(cls, value: object) -> object:
        """Decode the base64 text of a hash key into bytes.

        Used for all hash keys: identity, rate limit IP, reactivation code and
        case reference.

        Args:
            value: The raw value from the environment, or ready bytes.

        Returns:
            The key as bytes, or the value unchanged if it is not a text.

        Raises:
            ValueError: The text is not valid base64. The message never
                shows the key.
        """
        if not isinstance(value, str):
            return value

        # `validate=True` refuses every character that is not base64,
        # instead of skipping it silently.
        try:
            return base64.b64decode(value.strip(), validate=True)
        except binascii.Error as error:
            raise ValueError("must be valid base64") from error

    @field_validator("identity_hash_key")
    @classmethod
    def check_identity_hash_key(
        cls, identity_hash_key: SecretBytes, information: ValidationInfo
    ) -> SecretBytes:
        """Check the length of the identity hash key and that it is its own key.

        Args:
            identity_hash_key: The decoded key.
            information: The fields that Pydantic has already checked. The
                encryption keys come before this field, so they are there
                when valid.

        Returns:
            The same key.

        Raises:
            ValueError: The key is not 32 bytes long, or it is equal to an
                encryption key. The message never shows a key.
        """
        # 32 bytes is the output length of SHA-256, the usual minimum for
        # an HMAC key (MEMORY D-124).
        key = identity_hash_key.get_secret_value()
        if len(key) != IDENTITY_HASH_KEY_LENGTH_IN_BYTES:
            raise ValueError(
                f"must be {IDENTITY_HASH_KEY_LENGTH_IN_BYTES} bytes long "
                "after base64 decoding"
            )

        # One leaked key must never break both the encryption and the
        # identity hash (SECURITY §5.4). If the encryption keys are wrong,
        # Pydantic already reports them, so this check is skipped then.
        keys_by_version = information.data.get("encryption_keys")
        if keys_by_version is not None and any(
            key == encryption_key.get_secret_value()
            for encryption_key in keys_by_version.values()
        ):
            raise ValueError("must not be equal to any key in ENCRYPTION_KEYS")
        return identity_hash_key

    @field_validator("rate_limit_ip_hash_key")
    @classmethod
    def check_rate_limit_ip_hash_key(
        cls, rate_limit_ip_hash_key: SecretBytes, information: ValidationInfo
    ) -> SecretBytes:
        """Check the length of the IP hash key and that it is its own key.

        Args:
            rate_limit_ip_hash_key: The decoded key.
            information: The fields that Pydantic has already checked. The
                encryption keys and the identity hash key come before this
                field, so they are there when valid.

        Returns:
            The same key.

        Raises:
            ValueError: The key is not 32 bytes long, or it is equal to the
                identity hash key or to an encryption key. The message never
                shows a key.
        """
        # 32 bytes is the output length of SHA-256, the usual minimum for an
        # HMAC key (MEMORY D-124, D-181).
        key = rate_limit_ip_hash_key.get_secret_value()
        if len(key) != RATE_LIMIT_IP_HASH_KEY_LENGTH_IN_BYTES:
            raise ValueError(
                f"must be {RATE_LIMIT_IP_HASH_KEY_LENGTH_IN_BYTES} bytes long "
                "after base64 decoding"
            )

        # One key, one purpose: a leaked key must never break the identity
        # hash or the encryption too. A key that is already wrong is
        # reported by Pydantic, so it is skipped here.
        identity_hash_key = information.data.get("identity_hash_key")
        if identity_hash_key is not None and (
            key == identity_hash_key.get_secret_value()
        ):
            raise ValueError("must not be equal to IDENTITY_HASH_KEY")
        keys_by_version = information.data.get("encryption_keys")
        if keys_by_version is not None and any(
            key == encryption_key.get_secret_value()
            for encryption_key in keys_by_version.values()
        ):
            raise ValueError("must not be equal to any key in ENCRYPTION_KEYS")
        return rate_limit_ip_hash_key

    @field_validator("reactivation_code_hash_key")
    @classmethod
    def check_reactivation_code_hash_key(
        cls, reactivation_code_hash_key: SecretBytes, information: ValidationInfo
    ) -> SecretBytes:
        """Check the length of the reactivation code key and that it is its own key.

        Args:
            reactivation_code_hash_key: The decoded key.
            information: The fields that Pydantic has already checked. The
                encryption keys and the other two hash keys come before this
                field, so they are there when valid.

        Returns:
            The same key.

        Raises:
            ValueError: The key is not 32 bytes long, or it is equal to another
                hash key or to an encryption key. The message never shows a
                key.
        """
        # 32 bytes is the output length of SHA-256, the usual minimum for an
        # HMAC key (MEMORY D-124, D-196).
        key = reactivation_code_hash_key.get_secret_value()
        if len(key) != REACTIVATION_CODE_HASH_KEY_LENGTH_IN_BYTES:
            raise ValueError(
                f"must be {REACTIVATION_CODE_HASH_KEY_LENGTH_IN_BYTES} bytes long "
                "after base64 decoding"
            )

        # One key, one purpose: a leaked key must never break another hash or
        # the encryption too. A key that is already wrong is reported by
        # Pydantic, so it is skipped here.
        identity_hash_key = information.data.get("identity_hash_key")
        if identity_hash_key is not None and (
            key == identity_hash_key.get_secret_value()
        ):
            raise ValueError("must not be equal to IDENTITY_HASH_KEY")
        rate_limit_ip_hash_key = information.data.get("rate_limit_ip_hash_key")
        if rate_limit_ip_hash_key is not None and (
            key == rate_limit_ip_hash_key.get_secret_value()
        ):
            raise ValueError("must not be equal to RATE_LIMIT_IP_HASH_KEY")
        keys_by_version = information.data.get("encryption_keys")
        if keys_by_version is not None and any(
            key == encryption_key.get_secret_value()
            for encryption_key in keys_by_version.values()
        ):
            raise ValueError("must not be equal to any key in ENCRYPTION_KEYS")
        return reactivation_code_hash_key

    @field_validator("case_reference_hash_key")
    @classmethod
    def check_case_reference_hash_key(
        cls, case_reference_hash_key: SecretBytes, information: ValidationInfo
    ) -> SecretBytes:
        """Check the length of the case reference key and that it is its own key.

        Args:
            case_reference_hash_key: The decoded key.
            information: The fields that Pydantic has already checked. The
                encryption keys and the other hash keys come before this field,
                so they are there when valid.

        Returns:
            The same key.

        Raises:
            ValueError: The key is not 32 bytes long, or it is equal to another
                hash key or to an encryption key. The message never shows a
                key.
        """
        # 32 bytes is the output length of SHA-256, the usual minimum for an
        # HMAC key (MEMORY D-124, D-382).
        key = case_reference_hash_key.get_secret_value()
        if len(key) != CASE_REFERENCE_HASH_KEY_LENGTH_IN_BYTES:
            raise ValueError(
                f"must be {CASE_REFERENCE_HASH_KEY_LENGTH_IN_BYTES} bytes long "
                "after base64 decoding"
            )

        # One key, one purpose: a leaked key must never break another hash or
        # the encryption too. A key that is already wrong is reported by
        # Pydantic, so it is skipped here.
        for other_key_name in (
            "identity_hash_key",
            "rate_limit_ip_hash_key",
            "reactivation_code_hash_key",
        ):
            other_key = information.data.get(other_key_name)
            if other_key is not None and key == other_key.get_secret_value():
                raise ValueError(f"must not be equal to {other_key_name.upper()}")
        keys_by_version = information.data.get("encryption_keys")
        if keys_by_version is not None and any(
            key == encryption_key.get_secret_value()
            for encryption_key in keys_by_version.values()
        ):
            raise ValueError("must not be equal to any key in ENCRYPTION_KEYS")
        return case_reference_hash_key

    @field_validator("supabase_url")
    @classmethod
    def check_supabase_url(cls, supabase_url: HttpUrl) -> HttpUrl:
        """Check that the Supabase URL has only a scheme and a host.

        The token check adds the path of the public keys itself, so a path
        here would build a wrong address.

        Args:
            supabase_url: The URL, already checked by Pydantic as an http or
                https address.

        Returns:
            The same URL.

        Raises:
            ValueError: The URL has a path, a query, a fragment or a user
                name.
        """
        # Pydantic gives a URL without a path the path "/".
        has_only_scheme_and_host = (
            supabase_url.username is None
            and supabase_url.password is None
            and supabase_url.path in (None, "/")
            and supabase_url.query is None
            and supabase_url.fragment is None
        )
        if not has_only_scheme_and_host:
            raise ValueError(
                "must look like https://host or http://host:port, without a path"
            )
        return supabase_url

    @field_validator("supabase_jwt_issuer")
    @classmethod
    def check_supabase_jwt_issuer(cls, issuer: str) -> str:
        """Check that the issuer looks like the `iss` claim of Supabase.

        Supabase writes `<project address>/auth/v1` into every access token.
        The token check compares the claim exactly with this setting, so a
        small mistake here would reject every token.

        Args:
            issuer: The issuer text.

        Returns:
            The same issuer.

        Raises:
            ValueError: The issuer has a wrong form.
        """
        parts = urlsplit(issuer)
        has_issuer_form = (
            parts.scheme in ("http", "https")
            and parts.hostname is not None
            and "@" not in parts.netloc
            and _has_valid_port(parts)
            and parts.path == "/auth/v1"
            and "?" not in issuer
            and "#" not in issuer
            and issuer == issuer.strip()
        )
        if not has_issuer_form:
            raise ValueError(
                "must look like https://host/auth/v1 or http://host:port/auth/v1"
            )
        return issuer

    @field_validator("supabase_secret_key")
    @classmethod
    def check_supabase_secret_key(cls, secret_key: SecretStr) -> SecretStr:
        """Check that the secret key is a new Supabase secret key.

        The prefix finds the publishable key in the wrong variable, and a
        legacy `service_role` key, which Supabase is ending (MEMORY D-052).

        Args:
            secret_key: The key.

        Returns:
            The same key.

        Raises:
            ValueError: The key does not start with `sb_secret_`. The message
                never shows the key.
        """
        if not secret_key.get_secret_value().startswith(SUPABASE_SECRET_KEY_PREFIX):
            raise ValueError(f"must start with {SUPABASE_SECRET_KEY_PREFIX}")
        return secret_key

    @field_validator("supabase_publishable_key")
    @classmethod
    def check_supabase_publishable_key(cls, publishable_key: SecretStr) -> SecretStr:
        """Check that the publishable key is a new Supabase publishable key.

        The prefix finds the secret key in the wrong variable, so the secret
        key is never sent where the publishable key belongs, and a legacy
        `anon` key (MEMORY D-052).

        Args:
            publishable_key: The key.

        Returns:
            The same key.

        Raises:
            ValueError: The key does not start with `sb_publishable_`. The
                message never shows the key.
        """
        if not publishable_key.get_secret_value().startswith(
            SUPABASE_PUBLISHABLE_KEY_PREFIX
        ):
            raise ValueError(f"must start with {SUPABASE_PUBLISHABLE_KEY_PREFIX}")
        return publishable_key

    @field_validator("chunk_target_tokens")
    @classmethod
    def check_chunk_target_tokens(
        cls, target_tokens: int, information: ValidationInfo
    ) -> int:
        """Check that the target size fits into the maximum size.

        Args:
            target_tokens: The size at which a chunk is full.
            information: The fields that Pydantic has already checked. The
                maximum comes before this field, so it is there when valid.

        Returns:
            The same size.

        Raises:
            ValueError: The target is larger than the maximum.
        """
        max_tokens = information.data.get("chunk_max_tokens")
        if max_tokens is not None and target_tokens > max_tokens:
            raise ValueError("must not be larger than CHUNK_MAX_TOKENS")
        return target_tokens

    @field_validator("chunk_overlap_tokens")
    @classmethod
    def check_chunk_overlap_tokens(
        cls, overlap_tokens: int, information: ValidationInfo
    ) -> int:
        """Check that a chunk has room for more than its overlap.

        Args:
            overlap_tokens: How much of the chunk before is repeated.
            information: The fields that Pydantic has already checked. The
                target comes before this field, so it is there when valid.

        Returns:
            The same size.

        Raises:
            ValueError: The overlap is not smaller than the target.
        """
        target_tokens = information.data.get("chunk_target_tokens")
        if target_tokens is not None and overlap_tokens >= target_tokens:
            raise ValueError("must be smaller than CHUNK_TARGET_TOKENS")
        return overlap_tokens

    @field_validator("retrieval_candidates_per_method")
    @classmethod
    def check_retrieval_candidates_per_method(
        cls, candidates: int, information: ValidationInfo
    ) -> int:
        """Check that one search can already give all chunks that are wanted.

        Args:
            candidates: How many chunks each query gets from each search.
            information: The fields that Pydantic has already checked. The
                top comes before this field, so it is there when valid.

        Returns:
            The same number.

        Raises:
            ValueError: There are fewer candidates than wanted chunks.
        """
        top_k = information.data.get("retrieval_top_k")
        if top_k is not None and candidates < top_k:
            raise ValueError("must not be smaller than RETRIEVAL_TOP_K")
        return candidates

    @field_validator("llm_fallback_model_text")
    @classmethod
    def check_llm_fallback(
        cls, text_model_name: str | None, information: ValidationInfo
    ) -> str | None:
        """Check that all three settings of the fallback are set, or none.

        With a half set, nobody would see that the fallback never works until
        the primary model fails.

        Args:
            text_model_name: The text model of the fallback, or `None`.
            information: The fields that Pydantic has already checked. The
                other two come before this field, so they are there when valid.

        Returns:
            The same model name.

        Raises:
            ValueError: One or two of the three are missing. The message names
                only the variables.
        """
        other_names = ("llm_fallback_provider", "llm_fallback_model_vision")
        # A wrong value is not there, and it has an error of its own.
        if any(name not in information.data for name in other_names):
            return text_model_name
        values = (text_model_name, *(information.data[name] for name in other_names))
        if 0 < values.count(None) < len(values):
            raise ValueError(
                "LLM_FALLBACK_PROVIDER, LLM_FALLBACK_MODEL_VISION and "
                "LLM_FALLBACK_MODEL_TEXT must be set together or not at all"
            )
        return text_model_name

    @field_validator("llm_fallback_model_vision", "llm_fallback_model_text")
    @classmethod
    def check_fallback_is_another_model(
        cls, fallback_model_name: str | None, information: ValidationInfo
    ) -> str | None:
        """Check that the fallback is not the primary model once more.

        Such a fallback fails together with the primary model and is only a
        third paid call to it. Vision is compared with vision and text with
        text. The same provider with another model is allowed.

        Args:
            fallback_model_name: The fallback model, or `None`.
            information: The fields that Pydantic has already checked. The
                primary settings and the provider of the fallback come before
                both fields, so they are there when valid.

        Returns:
            The same model name.

        Raises:
            ValueError: Provider and model are the same as the primary ones.
                The message names only the variable.
        """
        primary_field_name = str(information.field_name).replace("_fallback", "")
        primary_provider = information.data.get("llm_provider")
        if (
            fallback_model_name is not None
            and primary_provider is not None
            and information.data.get("llm_fallback_provider") == primary_provider
            and information.data.get(primary_field_name) == fallback_model_name
        ):
            raise ValueError(
                f"must not be the same model as {primary_field_name.upper()} when "
                "the provider is the same too"
            )
        return fallback_model_name

    @field_validator("llm_provider", "llm_fallback_provider")
    @classmethod
    def check_llm_provider(
        cls, llm_provider: str | None, information: ValidationInfo
    ) -> str | None:
        """Check that production never uses the fake provider.

        The fake calls no real model, so no user could get a real answer.

        Args:
            llm_provider: The provider, or `None` when it is not set.
            information: The fields that Pydantic has already checked.
                `app_env` comes before this field, so it is there when valid.

        Returns:
            The same provider.

        Raises:
            ValueError: The provider is `fake` in production.
        """
        if llm_provider == "fake" and information.data.get("app_env") == "production":
            raise ValueError("must not be fake when APP_ENV is production")
        return llm_provider

    @field_validator("google_cloud_location", "embedding_location")
    @classmethod
    def check_google_cloud_location(cls, location: str | None) -> str | None:
        """Check that the AI models run inside the EU (SECURITY §9.2).

        The location also becomes a part of the web address of the provider, so
        only a known name is safe.

        Args:
            location: The location, or `None` when it is not set.

        Returns:
            The same location.

        Raises:
            ValueError: The location is not in the list.
        """
        if location is not None and location not in ALLOWED_GOOGLE_CLOUD_LOCATIONS:
            raise ValueError(
                f"must be one of {', '.join(ALLOWED_GOOGLE_CLOUD_LOCATIONS)}"
            )
        return location

    @field_validator("google_cloud_credentials_json")
    @classmethod
    def check_google_cloud_credentials_json(
        cls, credentials_json: SecretStr | None
    ) -> SecretStr | None:
        """Check that the credentials are the key file of a service account.

        Without this check, a wrong value would stop only the first letter of a
        user, long after the start.

        Args:
            credentials_json: The JSON text as a secret, or `None` when it is
                not set.

        Returns:
            The same text.

        Raises:
            ValueError: The text is no JSON object, has another type, or misses
                a field. The message never shows a part of the value.
        """
        if credentials_json is None:
            return None

        # The error of the JSON reader keeps the whole text. So it ends here, and
        # our own error is raised outside the `except` and is not tied to it.
        try:
            credentials = json.loads(credentials_json.get_secret_value())
        except ValueError:
            credentials = None
        if not isinstance(credentials, dict):
            raise ValueError("must be a JSON object")

        # Another type, for example the login of a person, needs other fields.
        if credentials.get("type") != GOOGLE_CLOUD_CREDENTIALS_TYPE:
            raise ValueError(f"must have the type {GOOGLE_CLOUD_CREDENTIALS_TYPE}")
        for field_name in NEEDED_GOOGLE_CLOUD_CREDENTIALS_FIELDS:
            field_value = credentials.get(field_name)
            if not isinstance(field_value, str) or not field_value.strip():
                raise ValueError(f"must have a text in the field {field_name}")
        return credentials_json

    @field_validator(
        "prompt_version_letter_reading",
        "prompt_version_translation",
        "prompt_version_authority_recognition",
        "prompt_version_explanation",
        "prompt_version_reply_preview",
        "prompt_version_reply_chat_answer",
        "prompt_version_explanation_chat",
        "prompt_version_german_letter",
        "prompt_version_mcp_explain_official_topic",
    )
    @classmethod
    def check_prompt_version(
        cls, version_number: int, information: ValidationInfo
    ) -> int:
        """Check that the prompt file of this version can be used.

        Without this check, a wrong version would stop only the first letter of
        a user, long after the start. The end of the field name is the step.

        Args:
            version_number: The version from the settings.
            information: It names the field that is checked.

        Returns:
            The same version.

        Raises:
            ValueError: The file is missing, empty or not UTF-8. The message
                names the file.
        """
        step_name = str(information.field_name).removeprefix("prompt_version_")
        try:
            load_prompt_file(PromptStep(step_name), version_number)
        except PromptFileInvalidError as error:
            raise ValueError(str(error)) from error
        return version_number

    @field_validator("vapid_public_key")
    @classmethod
    def check_vapid_public_key(cls, public_key: str | None) -> str | None:
        """Check that the public key for Web Push is a real key.

        Args:
            public_key: The key as base64url, or `None` when it is not set.

        Returns:
            The same key.

        Raises:
            ValueError: The key is broken. The message never shows the key.
        """
        if public_key is not None:
            decode_public_key(public_key)
        return public_key

    @field_validator("vapid_private_key")
    @classmethod
    def check_vapid_private_key(
        cls, private_key: SecretStr | None, information: ValidationInfo
    ) -> SecretStr | None:
        """Check the private key for Web Push and that it fits the public key.

        With a wrong pair, every push service would refuse every message.

        Args:
            private_key: The key as base64url, or `None` when it is not set.
            information: The fields that Pydantic has already checked. The
                public key comes before this field, so it is there when valid.

        Returns:
            The same key.

        Raises:
            ValueError: The key is broken, or it belongs to another public key.
                The message never shows a key.
        """
        if private_key is None:
            return None
        load_vapid_private_key(private_key.get_secret_value())
        public_key = information.data.get("vapid_public_key")
        if public_key is not None and not is_vapid_key_pair(
            public_key, private_key.get_secret_value()
        ):
            raise ValueError("must be the private key of VAPID_PUBLIC_KEY")
        return private_key

    @field_validator("vapid_subject")
    @classmethod
    def check_vapid_subject(
        cls, subject: SecretStr | None, information: ValidationInfo
    ) -> SecretStr | None:
        """Check the contact for Web Push, and that all three settings are set or none.

        With a half set, nobody would see that push never works.

        Args:
            subject: The contact, or `None` when it is not set.
            information: The fields that Pydantic has already checked. The two
                keys come before this field, so they are there when valid.

        Returns:
            The same contact.

        Raises:
            ValueError: The contact has a wrong form, or one or two of the
                three settings are missing. The message shows no value.
        """
        if subject is not None and not is_vapid_subject(subject.get_secret_value()):
            raise ValueError("must look like mailto:name@example.com or https://host")
        other_names = ("vapid_public_key", "vapid_private_key")
        # A wrong key is not there, and it has an error of its own.
        if any(name not in information.data for name in other_names):
            return subject
        values = (subject, *(information.data[name] for name in other_names))
        if 0 < values.count(None) < len(values):
            raise ValueError(
                "VAPID_PUBLIC_KEY, VAPID_PRIVATE_KEY and VAPID_SUBJECT must be set "
                "together or not at all"
            )
        return subject

    @field_validator("mailjet_api_key", "mailjet_api_secret")
    @classmethod
    def check_mailjet_login(cls, login_value: SecretStr | None) -> SecretStr | None:
        """Check that the key and the secret can be a login.

        Args:
            login_value: The key or the secret, or `None` when it is not set.

        Returns:
            The same value.

        Raises:
            ValueError: The value has a space, a colon or a sign that does not
                fit into the login. The message never shows the value.
        """
        if (
            login_value is not None
            and re.fullmatch(r"[!-9;-~]+", login_value.get_secret_value()) is None
        ):
            raise ValueError("must have only printable ASCII signs, no space, no colon")
        return login_value

    @field_validator("email_sender_address")
    @classmethod
    def check_email_sender_address(
        cls, sender_address: SecretStr | None, information: ValidationInfo
    ) -> SecretStr | None:
        """Check the sender address, and that all three settings are set or none.

        With a half set, nobody would see that no email is ever sent.

        Args:
            sender_address: The address, or `None` when it is not set.
            information: The fields that Pydantic has already checked. The key
                and the secret come before this field, so they are there when
                valid.

        Returns:
            The same address.

        Raises:
            ValueError: The address has a wrong form, or one or two of the three
                settings are missing. The message shows no value.
        """
        if sender_address is not None and not is_single_email_address(
            sender_address.get_secret_value()
        ):
            raise ValueError("must be one email address without a name")
        other_names = ("mailjet_api_key", "mailjet_api_secret")
        # A wrong login value is not there, and it has an error of its own.
        if any(name not in information.data for name in other_names):
            return sender_address
        values = (sender_address, *(information.data[name] for name in other_names))
        if 0 < values.count(None) < len(values):
            raise ValueError(
                "MAILJET_API_KEY, MAILJET_API_SECRET and EMAIL_SENDER_ADDRESS must "
                "be set together or not at all"
            )
        return sender_address

    @field_validator("stripe_secret_key")
    @classmethod
    def check_stripe_secret_key(cls, secret_key: SecretStr | None) -> SecretStr | None:
        """Refuse every key that is not from the test mode of Stripe.

        Args:
            secret_key: The key, or `None` when it is not set.

        Returns:
            The same key, or `None` for a text with only spaces.

        Raises:
            ValueError: It is a live key or no secret key. The message never
                shows a part of the value.
        """
        if secret_key is None or not secret_key.get_secret_value().strip():
            return None
        if STRIPE_SECRET_KEY_PATTERN.fullmatch(secret_key.get_secret_value()) is None:
            raise ValueError("must be a secret key of the test mode of Stripe")
        return secret_key

    @field_validator("stripe_webhook_secret")
    @classmethod
    def check_stripe_webhook_secret(
        cls, webhook_secret: SecretStr | None
    ) -> SecretStr | None:
        """Refuse every text that is not a webhook secret of Stripe.

        Args:
            webhook_secret: The secret, or `None` when it is not set.

        Returns:
            The same secret, or `None` for a text with only spaces.

        Raises:
            ValueError: It has another form. The message never shows a part of
                the value.
        """
        if webhook_secret is None or not webhook_secret.get_secret_value().strip():
            return None
        if (
            STRIPE_WEBHOOK_SECRET_PATTERN.fullmatch(webhook_secret.get_secret_value())
            is None
        ):
            raise ValueError("must be a webhook secret of Stripe")
        return webhook_secret

    @field_validator("sentry_dsn")
    @classmethod
    def check_sentry_dsn(cls, sentry_dsn: SecretStr | None) -> SecretStr | None:
        """Check that the DSN names a Sentry project in the EU.

        Args:
            sentry_dsn: The DSN as a secret, or `None` when it is not set.

        Returns:
            The same DSN, or `None` for a text with only spaces.

        Raises:
            ValueError: The DSN has a wrong form. The message never shows a part
                of the value.
        """
        if sentry_dsn is None or not sentry_dsn.get_secret_value().strip():
            return None
        if SENTRY_DSN_PATTERN.fullmatch(sentry_dsn.get_secret_value()) is None:
            raise ValueError(
                "must look like https://<public key>@o<organisation number>"
                ".ingest.de.sentry.io/<project number>"
            )
        return sentry_dsn

    @field_validator("render_git_commit")
    @classmethod
    def ignore_wrong_git_commit(cls, git_commit: str | None) -> str | None:
        """Use only a real commit id. Every other text counts as missing.

        Args:
            git_commit: The value that the host has set, or `None`.

        Returns:
            The commit id, or `None`. The release is only a help for reading a
            report, so a strange value must not stop the start.
        """
        if git_commit is None or GIT_COMMIT_PATTERN.fullmatch(git_commit) is None:
            return None
        return git_commit


def load_settings(environment_file: Path | None = DEFAULT_ENVIRONMENT_FILE) -> Settings:
    """Read and check all settings.

    Environment variables win over values in the `.env` file.

    Args:
        environment_file: The `.env` file to read. A missing file is skipped.
            `None` reads only environment variables (used by tests).

    Returns:
        The checked settings.

    Raises:
        InvalidSettingsError: A required setting is missing, or a setting has
            a wrong value.
    """
    # Pydantic reads every setting and checks its type and allowed values.
    # If anything is wrong, it raises one ValidationError with all problems.
    try:
        return Settings(_env_file=environment_file)
    except ValidationError as error:
        # Build one short line per problem: the variable name and the reason.
        # We use only the field name and Pydantic's message, never the input.
        problems = [
            f"{str(problem['loc'][0]).upper()} ({problem['msg']})"
            for problem in error.errors()
        ]

        # Stop with one clear message that also says how to fix it.
        # `from error` keeps the Pydantic error for debugging; it has no values.
        message = (
            "Missing or invalid settings: "
            + "; ".join(problems)
            + ". Set them as environment variables or in server_side/.env "
            + "(see server_side/.env.example)."
        )
        raise InvalidSettingsError(message) from error


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return the app settings, read only once.

    The first call reads and checks the settings. Later calls return the same
    object, so the environment is not read again for every request.

    Returns:
        The checked settings.

    Raises:
        InvalidSettingsError: A required setting is missing, or a setting has
            a wrong value.
    """
    return load_settings()
