from logging.config import fileConfig

from sqlalchemy import engine_from_config
from sqlalchemy import pool

from alembic import context

# this is the Alembic Config object, which provides
# access to the values within the .ini file in use.
config = context.config

# Interpret the config file for Python logging.
# This line sets up loggers basically.
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

# add your model's MetaData object here
# for 'autogenerate' support
# Import SQLModel metadata without triggering the application's eager DB bootstrap.
import os
os.environ["EVOLVE_ALEMBIC_CONTEXT"] = "1"
from app.models import SQLModel
from app.config import DATABASE_URL

target_metadata = SQLModel.metadata

# Set the sqlalchemy.url in the config.
# Użyj znormalizowanego DATABASE_URL z app.config (schemat postgresql+psycopg://),
# a nie surowej zmiennej środowiskowej (postgres:// od Render/Neon), aby Alembic
# i aplikacja posługiwały się tym samym sterownikiem psycopg 3.
current_url = config.get_main_option("sqlalchemy.url")
live_url = DATABASE_URL
if not current_url or "driver://user:pass" in current_url:
    config.set_main_option("sqlalchemy.url", live_url)


def run_migrations_offline() -> None:
    """Run migrations in 'offline' mode.

    This configures the context with just a URL
    and not an Engine, though an Engine is acceptable
    here as well.  By skipping the Engine creation
    we don't even need a DBAPI to be available.

    Calls to context.execute() here emit the given string to the
    script output.

    """
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Run migrations in 'online' mode.

    In this scenario we need to create an Engine
    and associate a connection with the context.

    """
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )

    with connectable.connect() as connection:
        context.configure(
            connection=connection, target_metadata=target_metadata
        )

        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
