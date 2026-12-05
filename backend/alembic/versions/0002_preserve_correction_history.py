"""preserve corrections when invoices are reprocessed"""

from alembic import op
import sqlalchemy as sa

revision = "0002"
down_revision = "0001"


def upgrade() -> None:
    op.drop_constraint("corrections_invoice_id_fkey", "corrections", type_="foreignkey")
    op.alter_column("corrections", "invoice_id", existing_type=sa.UUID(), nullable=True)
    op.create_foreign_key(
        "corrections_invoice_id_fkey",
        "corrections",
        "invoices",
        ["invoice_id"],
        ["id"],
        ondelete="SET NULL",
    )


def downgrade() -> None:
    connection = op.get_bind()
    orphan_count = connection.scalar(
        sa.text("SELECT count(*) FROM corrections WHERE invoice_id IS NULL")
    )
    if orphan_count:
        raise RuntimeError("Cannot restore the required invoice reference while orphaned correction history exists")

    op.drop_constraint("corrections_invoice_id_fkey", "corrections", type_="foreignkey")
    op.alter_column("corrections", "invoice_id", existing_type=sa.UUID(), nullable=False)
    op.create_foreign_key(
        "corrections_invoice_id_fkey",
        "corrections",
        "invoices",
        ["invoice_id"],
        ["id"],
        ondelete="CASCADE",
    )
