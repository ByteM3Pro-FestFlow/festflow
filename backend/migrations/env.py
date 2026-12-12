from logging.config import fileConfig

from alembic import context
from geoalchemy2 import alembic_helpers
from sqlalchemy import create_engine, pool

from festflow import config
from festflow.models import Base

if context.config.config_file_name is not None:
    fileConfig(context.config.config_file_name, disable_existing_loggers=False)


def run_migrations() -> None:
    engine = create_engine(
        config.DATABASE_URL,
        poolclass=pool.NullPool,
        # Imaginea PostGIS pune și schema „tiger” în cale; autogenerate ar vrea să-i șteargă tabelele.
        connect_args={"options": "-csearch_path=public"},
    )
    with engine.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=Base.metadata,
            include_object=alembic_helpers.include_object,
            render_item=alembic_helpers.render_item,
            process_revision_directives=alembic_helpers.writer,
        )
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    raise SystemExit("Migrările se rulează doar cu o bază de date pornită.")
run_migrations()
