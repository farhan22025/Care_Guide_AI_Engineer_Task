from datetime import date
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.api.dependencies import require_api_key
from app.api.services.documents import (
    get_document,
    get_document_events,
    get_document_invoices,
    list_documents,
    reprocess_document,
    serialize_document,
)
from app.api.services.invoices import get_invoice, serialize_invoice
from app.db.session import SessionLocal


router = APIRouter(dependencies=[Depends(require_api_key)])


@router.get("/documents")
def documents(
    status_filter: str | None = Query(default=None, alias="status"),
    supplier: str | None = None,
    created_from: date | None = None,
    created_to: date | None = None,
    invoice_date_from: date | None = None,
    invoice_date_to: date | None = None,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> dict:
    if created_from and created_to and created_from > created_to:
        raise HTTPException(status_code=422, detail="created_from must not be after created_to")
    if invoice_date_from and invoice_date_to and invoice_date_from > invoice_date_to:
        raise HTTPException(
            status_code=422,
            detail="invoice_date_from must not be after invoice_date_to",
        )
    with SessionLocal() as session:
        return list_documents(
            session,
            status_filter,
            supplier,
            created_from,
            created_to,
            invoice_date_from,
            invoice_date_to,
            limit,
            offset,
        )


@router.get("/documents/{document_id}")
def document(document_id: UUID) -> dict:
    with SessionLocal() as session:
        item = get_document(session, document_id)
        if item is None:
            raise HTTPException(status_code=404, detail="Document not found")
        return serialize_document(item)


@router.get("/documents/{document_id}/events")
def document_events(document_id: UUID) -> list[dict]:
    with SessionLocal() as session:
        events = get_document_events(session, document_id)
        if events is None:
            raise HTTPException(status_code=404, detail="Document not found")
        return [
            {
                "id": event.id,
                "stage": event.stage,
                "status": event.status,
                "detail": event.detail,
                "ts": event.ts,
            }
            for event in events
        ]


@router.get("/documents/{document_id}/invoices")
def document_invoices(document_id: UUID) -> list[dict]:
    with SessionLocal() as session:
        invoices = get_document_invoices(session, document_id)
        if invoices is None:
            raise HTTPException(status_code=404, detail="Document not found")
        result = []
        for invoice in invoices:
            data = get_invoice(session, invoice.id)
            if data is None:
                raise RuntimeError("Invoice disappeared while listing document invoices")
            result.append(serialize_invoice(*data))
        return result


@router.post("/documents/{document_id}/reprocess", status_code=status.HTTP_202_ACCEPTED)
def reprocess(document_id: UUID) -> dict:
    with SessionLocal() as session:
        try:
            document = reprocess_document(session, document_id)
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        if document is None:
            raise HTTPException(status_code=404, detail="Document not found")
        session.commit()
        return serialize_document(document)
