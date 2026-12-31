"""The form of the seed keys (DATA_MODEL §12)."""

SEED_KEY_MAX_CHARACTERS = 100

_SEED_KEY_WORDS = "[a-z0-9]+(-[a-z0-9]+)*"

# `authority:jobcenter` and `source:jobcenter:sgb-2-31`. The middle part of a
# source key is the last part of the key of its authority.
AUTHORITY_SEED_KEY_PATTERN = f"^authority:{_SEED_KEY_WORDS}$"
SOURCE_SEED_KEY_PATTERN = f"^source:{_SEED_KEY_WORDS}:{_SEED_KEY_WORDS}$"
