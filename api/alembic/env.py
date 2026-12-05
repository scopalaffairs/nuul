from alembic import context
from decouple import config as dcfg
from sqlalchemy import engine_from_config, inspect, pool

from api.infrastructure.database.engine import Base  # dein zentrales Base

target_metadata = Base.metadata


def include_object(obj, name, type_, reflected, compare_to):
    # Erlaube NUR unsere neuen Media-Tabellen/Indizes
    allowed_tables = {
        "media", 
        "media_renditions", 
        "media_aliases",
        "media_embeddings",
        "media_access_log", 
        "media_processing_queue"
    }
    if type_ == "table":
        return name in allowed_tables
    if type_ in {"index", "constraint"}:
        # Indizes/Constraints für unsere Tabellennamen zulassen
        tbl = getattr(getattr(obj, "table", None), "name", None)
        return tbl in allowed_tables
    return False


def run_migrations_offline():
    context.configure(
        url=dcfg("DATABASE_URL"),
        target_metadata=target_metadata,
        include_object=include_object,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online():
    cfg = context.config.get_section(context.config.config_ini_section)
    cfg["sqlalchemy.url"] = dcfg("DATABASE_URL")

    connectable = engine_from_config(
        cfg, prefix="sqlalchemy.", poolclass=pool.NullPool, future=True
    )
    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            include_object=include_object,
            compare_type=True,
            compare_server_default=True,
        )
        with context.begin_transaction():
            context.run_migrations()
