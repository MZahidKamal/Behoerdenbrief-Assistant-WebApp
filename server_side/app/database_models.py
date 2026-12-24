"""Import every table model, so `Base.metadata` holds all tables (DATA_MODEL §10).

`migrations/env.py` imports this module, so Alembic always sees the full set
of tables. A new table task adds its feature's `models.py` here.
"""

# Each import only puts the feature's tables into `Base.metadata`. The names
# are never used, so Ruff's unused-import rule is off for these lines.
from app.features.admin import models as admin_models  # noqa: F401
from app.features.authorities import models as authorities_models  # noqa: F401
from app.features.knowledge import models as knowledge_models  # noqa: F401
from app.features.mcp_access import models as mcp_access_models  # noqa: F401
from app.features.transactions import models as transactions_models  # noqa: F401
from app.features.users import models as users_models  # noqa: F401
