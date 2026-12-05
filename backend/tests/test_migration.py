import sqlalchemy as sa
from sqlalchemy import text

from app.db.session import engine


def test_database_migration_applies_and_tables_exist() -> None:
    with engine.connect() as connection:
        inspector = sa.inspect(connection)
        names = set(inspector.get_table_names())
        job_columns = {
            column["name"] for column in inspector.get_columns("jobs")
        }
        job_indexes = {
            index["name"] for index in inspector.get_indexes("jobs")
        }
        correction_columns = {
            column["name"] for column in inspector.get_columns("corrections")
        }
        invoice_columns = {
            column["name"] for column in inspector.get_columns("invoices")
        }
        correction_invoice = next(
            column for column in inspector.get_columns("corrections")
            if column["name"] == "invoice_id"
        )
    assert {"documents", "pages", "invoices", "line_items", "validation_issues",
            "processing_events", "corrections", "jobs", "chunks"} <= names
    assert correction_invoice["nullable"] is True
    assert {"heartbeat_at", "lease_token"} <= job_columns
    assert "uq_jobs_one_active_per_document" in job_indexes
    assert {
        "document_id",
        "invoice_key",
        "invoice_match_number",
        "page_start",
        "page_end",
    } <= correction_columns
    assert "identity_key" in invoice_columns
