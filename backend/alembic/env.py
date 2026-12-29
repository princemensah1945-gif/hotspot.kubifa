"""Alembic environment.

`target_metadata` is the shared declarative base. Importing a context's models
module is what registers its tables, so add one import per bounded context
below (`# noqa: F401` keeps linters quiet).

The database URL always comes from the process environment via app.config -
never from alembic.ini - so the same file works in dev and prod.
"""

from __future__ import annotations

from logging.config import fileConfig

from alembic import context

from app.admin import models 
from app.alerts.infrastructure.persistence.sqlalchemy import (  
    models as alert_models,
)
from app.branches.infrastructure.persistence.sqlalchemy import (  
    models as branch_models,
)
from app.core.config import get_settings
from app.core.db import build_engine
from app.devices.infrastructure.persistence.sqlalchemy import (  
    models as device_models,
)
from app.plans.infrastructure.persistence.sqlalchemy import (  
    models as plan_models,
)
from app.radius.infrastructure.persistence.sqlalchemy import ( 
    models as radius_models,
)
from app.schedules.infrastructure.persistence.sqlalchemy import ( 
    models as schedule_models,
)
from app.shared.persistence.base import Base
from app.templates.infrastructure.persistence.sqlalchemy import (  
    models as template_models,
)
from app.vouchers.infrastructure.persistence.sqlalchemy import ( 
    models as voucher_models,
)

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def run_migrations_offline() -> None:
    """Emit SQL to stdout without a DBAPI connection."""
    context.configure(
        url=get_settings().sqlalchemy_dsn,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Run migrations against a real connection."""
    connectable = build_engine()

    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            compare_type=True,
        )

        with context.begin_transaction():
            context.run_migrations()

    connectable.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
