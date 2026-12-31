"""Import every table model, so `Base.metadata` holds all tables (DATA_MODEL §10).

Three programs import this module at their start: the server (`app/main.py`),
the worker (`app/worker/celery_app.py`) and Alembic (`migrations/env.py`). A
foreign key names its target table only as a text, and SQLAlchemy looks for the
table when it saves a row. So a program that loaded only some models could not
save, for example, a knowledge source.

A new table task adds its feature's `models.py` here; a test finds a missing
one. A `models.py` imports only `core`, `integrations` and its own constants,
never a service or a task. So this import can never run in a circle.
"""

# Each import only puts the feature's tables into `Base.metadata`. The names
# are never used, so Ruff's unused-import rule is off for these lines.
from app.features.admin import models as admin_models  # noqa: F401
from app.features.authorities import models as authorities_models  # noqa: F401
from app.features.billing import models as billing_models  # noqa: F401
from app.features.cases import models as cases_models  # noqa: F401
from app.features.file_deletion import models as file_deletion_models  # noqa: F401
from app.features.initial_data import models as initial_data_models  # noqa: F401
from app.features.knowledge import models as knowledge_models  # noqa: F401
from app.features.letters import models as letters_models  # noqa: F401
from app.features.mcp_access import models as mcp_access_models  # noqa: F401
from app.features.notifications import models as notifications_models  # noqa: F401
from app.features.replies import models as replies_models  # noqa: F401
from app.features.transactions import models as transactions_models  # noqa: F401
from app.features.users import models as users_models  # noqa: F401
