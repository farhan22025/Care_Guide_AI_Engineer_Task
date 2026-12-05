"""retain stable invoice identity for correction replay"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0004"
down_revision = "0003"


def upgrade() -> None:
    op.add_column(
        "invoices",
        sa.Column("identity_key", postgresql.UUID(as_uuid=True), nullable=True),
    )
    op.execute("UPDATE invoices SET identity_key = id WHERE identity_key IS NULL")
    op.alter_column("invoices", "identity_key", nullable=False)
    op.create_unique_constraint("uq_invoices_identity_key", "invoices", ["identity_key"])

    op.add_column(
        "corrections",
        sa.Column("document_id", postgresql.UUID(as_uuid=True), nullable=True),
    )
    op.add_column(
        "corrections",
        sa.Column("invoice_key", postgresql.UUID(as_uuid=True), nullable=True),
    )
    op.add_column("corrections", sa.Column("invoice_match_number", sa.String(255)))
    op.add_column("corrections", sa.Column("page_start", sa.Integer()))
    op.add_column("corrections", sa.Column("page_end", sa.Integer()))
    op.execute(
        """
        UPDATE corrections AS correction
        SET document_id = invoice.document_id,
            invoice_key = invoice.identity_key,
            invoice_match_number = invoice.invoice_number,
            page_start = invoice.page_start,
            page_end = invoice.page_end
        FROM invoices AS invoice
        WHERE correction.invoice_id = invoice.id
        """
    )
    op.create_foreign_key(
        "corrections_document_id_fkey",
        "corrections",
        "documents",
        ["document_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.create_index("ix_corrections_invoice_key", "corrections", ["invoice_key"])


def downgrade() -> None:
    connection = op.get_bind()
    orphaned = connection.scalar(
        sa.text("SELECT count(*) FROM corrections WHERE invoice_id IS NULL")
    )
    changed_identities = connection.scalar(
        sa.text("SELECT count(*) FROM invoices WHERE identity_key <> id")
    )
    if orphaned or changed_identities:
        raise RuntimeError(
            "Cannot downgrade after correction history has been detached or replayed"
        )

    op.drop_index("ix_corrections_invoice_key", table_name="corrections")
    op.drop_constraint("corrections_document_id_fkey", "corrections", type_="foreignkey")
    op.drop_column("corrections", "page_end")
    op.drop_column("corrections", "page_start")
    op.drop_column("corrections", "invoice_match_number")
    op.drop_column("corrections", "invoice_key")
    op.drop_column("corrections", "document_id")
    op.drop_constraint("uq_invoices_identity_key", "invoices", type_="unique")
    op.drop_column("invoices", "identity_key")
