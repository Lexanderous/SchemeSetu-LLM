"""Alembic environment. Migrations run programmatically through schemesetu.db.migrate, or with `schemesetu db`."""

from alembic import context

from schemesetu.db.models import Base

connection = context.config.attributes["connection"]
_include = context.config.attributes.get("include_tables")


def include_object(obj, name, type_, reflected, compare_to):
    if type_ == "table":
        return name != "alembic_version" and (_include is None or name in _include)
    # functional and partial PostgreSQL indexes are created by hand-written operations
    return not (type_ == "index" and name and name.startswith(("ix_fts_", "ix_hnsw_", "ix_chunks_embedding")))


def render_item(type_, obj, autogen_context):
    if type_ == "type" and obj.__class__.__name__ == "EncryptedJSON":
        return "sa.Text()"
    if type_ == "type" and obj.__class__.__name__ == "Embedding":
        autogen_context.imports.add("from schemesetu.db.models import Embedding")
        return f"Embedding({obj.dim})"
    return False


context.configure(
    connection=connection,
    target_metadata=Base.metadata,
    include_object=include_object,
    render_item=render_item,
    render_as_batch=connection.dialect.name == "sqlite",
)
with context.begin_transaction():
    context.run_migrations()
