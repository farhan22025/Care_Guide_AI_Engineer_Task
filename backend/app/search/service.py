from datetime import date
from typing import Any
from uuid import UUID

from sqlalchemy import and_, func, select
from sqlalchemy.orm import Session

from app.db.models import Chunk, Document, Invoice
from app.search.indexer import embed_texts


def _filters(
    supplier: str | None,
    status: str | None,
    created_from: date | None,
    created_to: date | None,
    invoice_date_from: date | None,
    invoice_date_to: date | None,
) -> list[Any]:
    filters: list[Any] = []
    if status:
        filters.append(Document.status == status)
    if created_from:
        filters.append(func.date(Document.created_at) >= created_from)
    if created_to:
        filters.append(func.date(Document.created_at) <= created_to)
    invoice_filters = []
    if supplier:
        invoice_filters.append(Invoice.supplier_name.ilike(f"%{supplier}%"))
    if invoice_date_from:
        invoice_filters.append(Invoice.invoice_date >= invoice_date_from.isoformat())
    if invoice_date_to:
        invoice_filters.append(Invoice.invoice_date <= invoice_date_to.isoformat())
    if invoice_filters:
        filters.append(Document.invoices.any(and_(*invoice_filters)))
    return filters


def search_chunks(
    session: Session,
    query: str,
    mode: str,
    supplier: str | None,
    status: str | None,
    created_from: date | None,
    created_to: date | None,
    invoice_date_from: date | None,
    invoice_date_to: date | None,
    limit: int,
    offset: int,
) -> dict[str, Any]:
    filters = _filters(
        supplier,
        status,
        created_from,
        created_to,
        invoice_date_from,
        invoice_date_to,
    )
    if mode == "keyword":
        ts_query = func.websearch_to_tsquery("english", query)
        rank = func.ts_rank(Chunk.tsv, ts_query).label("score")
        statement = (
            select(Chunk, Document, rank)
            .join(Document, Document.id == Chunk.document_id)
            .where(Chunk.tsv.op("@@")(ts_query), *filters)
            .order_by(rank.desc(), Chunk.id)
        )
    else:
        vector = embed_texts([query])[0]
        distance = Chunk.embedding.cosine_distance(vector).label("score")
        statement = (
            select(Chunk, Document, distance)
            .join(Document, Document.id == Chunk.document_id)
            .where(Chunk.embedding.is_not(None), *filters)
            .order_by(distance, Chunk.id)
        )

    count_statement = select(func.count()).select_from(statement.order_by(None).subquery())
    total = session.scalar(count_statement) or 0
    rows = session.execute(statement.limit(limit).offset(offset)).all()
    return {
        "items": [
            {
                "document_id": str(document.id),
                "filename": document.filename,
                "status": document.status,
                "page_no": chunk.page_no,
                "text": chunk.text,
                "score": score,
            }
            for chunk, document, score in rows
        ],
        "total": total,
        "limit": limit,
        "offset": offset,
        "mode": mode,
    }
