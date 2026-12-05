from datetime import date
from typing import Any
from uuid import UUID

from sqlalchemy import and_, delete, func, select
from sqlalchemy.orm import Session

from app.db.models import (
    Chunk,
    Correction,
    Document,
    Invoice,
    Job,
    LineItem,
    Page,
    ProcessingEvent,
    ValidationIssue,
)


def serialize_document(document: Document) -> dict[str, Any]:
    return {
        "id": str(document.id),
        "filename": document.filename,
        "mime": document.mime,
        "size_bytes": document.size_bytes,
        "status": document.status,
        "page_count": document.page_count,
        "pages_done": document.pages_done,
        "error": document.error,
        "created_at": document.created_at,
        "updated_at": document.updated_at,
    }


def list_documents(
    session: Session,
    status: str | None,
    supplier: str | None,
    created_from: date | None,
    created_to: date | None,
    invoice_date_from: date | None,
    invoice_date_to: date | None,
    limit: int,
    offset: int,
) -> dict[str, Any]:
    filters = []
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

    statement = select(Document).where(*filters)
    total = session.scalar(select(func.count()).select_from(statement.subquery())) or 0
    documents = session.scalars(
        statement.order_by(Document.created_at.desc(), Document.id).limit(limit).offset(offset)
    ).all()
    return {
        "items": [serialize_document(document) for document in documents],
        "total": total,
        "limit": limit,
        "offset": offset,
    }


def get_document(session: Session, document_id: UUID) -> Document | None:
    return session.get(Document, document_id)


def get_document_events(session: Session, document_id: UUID) -> list[ProcessingEvent] | None:
    if session.get(Document, document_id) is None:
        return None
    return session.scalars(
        select(ProcessingEvent)
        .where(ProcessingEvent.document_id == document_id)
        .order_by(ProcessingEvent.ts, ProcessingEvent.id)
    ).all()


def get_document_invoices(session: Session, document_id: UUID) -> list[Invoice] | None:
    if session.get(Document, document_id) is None:
        return None
    return session.scalars(
        select(Invoice)
        .where(Invoice.document_id == document_id)
        .order_by(Invoice.page_start, Invoice.id)
    ).all()


def reprocess_document(session: Session, document_id: UUID) -> Document | None:
    document = session.scalar(
        select(Document).where(Document.id == document_id).with_for_update()
    )
    if document is None:
        return None
    if document.status not in ("failed", "needs_review"):
        raise ValueError("Document cannot be reprocessed in its current state")

    active_job = session.scalar(
        select(Job.id)
        .where(
            Job.document_id == document_id,
            Job.status.in_(("queued", "running")),
        )
        .limit(1)
    )
    if active_job is not None:
        raise ValueError("Document already has an active processing job")

    corrections = session.scalars(
        select(Correction).where(Correction.document_id == document_id)
    ).all()
    if any(
        correction.invoice_key is None
        or correction.page_start is None
        or correction.page_end is None
        for correction in corrections
    ):
        raise ValueError(
            "Document has correction history without a safe invoice identity; "
            "resolve it before reprocessing"
        )

    session.execute(delete(Chunk).where(Chunk.document_id == document_id))
    session.execute(delete(Page).where(Page.document_id == document_id))
    session.execute(delete(Invoice).where(Invoice.document_id == document_id))
    document.status = "queued"
    document.pages_done = 0
    document.error = None
    session.add(Job(document_id=document_id, status="queued", attempts=0))
    session.add(ProcessingEvent(
        document_id=document_id,
        stage="reprocess",
        status="queued",
        detail="Document reprocessing queued",
    ))
    session.flush()
    return document
