"""foundation tables"""

from alembic import op
import sqlalchemy as sa
from pgvector.sqlalchemy import Vector
from sqlalchemy.dialects import postgresql

revision = "0001"
down_revision = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.create_table(
        "documents",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("sha256", sa.String(64), nullable=False, unique=True),
        sa.Column("filename", sa.String(255), nullable=False),
        sa.Column("mime", sa.String(127), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("page_count", sa.Integer()),
        sa.Column("pages_done", sa.Integer(), nullable=False),
        sa.Column("error", sa.Text()),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()")),
    )
    op.create_table(
        "pages",
        sa.Column("document_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("documents.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("page_no", sa.Integer(), primary_key=True),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("method", sa.String(16), nullable=False),
        sa.Column("ocr_conf", sa.Numeric(5, 2)),
        sa.Column("tsv", postgresql.TSVECTOR()),
    )
    op.create_table(
        "invoices",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("document_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("documents.id", ondelete="CASCADE"), nullable=False),
        sa.Column("page_start", sa.Integer(), nullable=False),
        sa.Column("page_end", sa.Integer(), nullable=False),
        sa.Column("invoice_number", sa.String(255)),
        sa.Column("invoice_date", sa.String(10)),
        sa.Column("supplier_name", sa.String(255)),
        sa.Column("customer_name", sa.String(255)),
        sa.Column("subtotal", sa.Numeric(18, 4)),
        sa.Column("tax", sa.Numeric(18, 4)),
        sa.Column("total", sa.Numeric(18, 4)),
        sa.Column("currency", sa.String(16)),
        sa.Column("confidence", sa.Numeric(5, 4), nullable=False),
        sa.Column("review_status", sa.String(32), nullable=False),
        sa.Column("source", sa.String(16), nullable=False),
        sa.Column("raw_json", postgresql.JSONB(), nullable=False),
    )
    op.create_table("line_items",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("invoice_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("invoices.id", ondelete="CASCADE"), nullable=False),
        sa.Column("description", sa.Text()),
        sa.Column("quantity", sa.Numeric(18, 4)),
        sa.Column("unit_price", sa.Numeric(18, 4)),
        sa.Column("amount", sa.Numeric(18, 4)))
    op.create_table("validation_issues",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("invoice_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("invoices.id", ondelete="CASCADE"), nullable=False),
        sa.Column("code", sa.String(64), nullable=False),
        sa.Column("severity", sa.String(16), nullable=False),
        sa.Column("field", sa.String(64)),
        sa.Column("message", sa.Text(), nullable=False))
    op.create_table("processing_events",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("document_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("documents.id", ondelete="CASCADE"), nullable=False),
        sa.Column("stage", sa.String(64), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("detail", sa.Text()),
        sa.Column("ts", sa.DateTime(timezone=True), server_default=sa.text("now()")))
    op.create_table("corrections",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("invoice_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("invoices.id", ondelete="CASCADE"), nullable=False),
        sa.Column("field", sa.String(64), nullable=False),
        sa.Column("old_value", sa.Text()),
        sa.Column("new_value", sa.Text()),
        sa.Column("ts", sa.DateTime(timezone=True), server_default=sa.text("now()")))
    op.create_table("jobs",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("document_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("documents.id", ondelete="CASCADE"), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("locked_at", sa.DateTime(timezone=True)),
        sa.Column("run_after", sa.DateTime(timezone=True)),
        sa.Column("error", sa.Text()))
    op.create_table("chunks",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("document_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("documents.id", ondelete="CASCADE"), nullable=False),
        sa.Column("page_no", sa.Integer(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("embedding", Vector(384)),
        sa.Column("tsv", postgresql.TSVECTOR()))
    op.execute("CREATE INDEX ix_documents_status ON documents(status)")
    op.execute("CREATE INDEX ix_invoices_supplier_invoice ON invoices(supplier_name, invoice_number)")
    op.execute("CREATE INDEX ix_pages_tsv ON pages USING GIN(tsv)")
    op.execute("CREATE INDEX ix_chunks_tsv ON chunks USING GIN(tsv)")
    op.execute("CREATE INDEX ix_chunks_embedding ON chunks USING hnsw (embedding vector_cosine_ops)")


def downgrade() -> None:
    op.drop_table("chunks")
    op.drop_table("jobs")
    op.drop_table("corrections")
    op.drop_table("processing_events")
    op.drop_table("validation_issues")
    op.drop_table("line_items")
    op.drop_table("invoices")
    op.drop_table("pages")
    op.drop_table("documents")
