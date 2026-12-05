import sqlalchemy as sa
from sqlalchemy import text

from app.db.session import engine


def test_database_migration_applies_and_tables_exist() -> None:
    with engine.connect() as connection:
        names = set(sa.inspect(connection).get_table_names())
    assert {"documents", "pages", "invoices", "line_items", "validation_issues",
            "processing_events", "corrections", "jobs", "chunks"} <= names
