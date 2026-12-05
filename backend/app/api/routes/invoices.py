from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request

from app.api.dependencies import require_api_key
from app.api.schemas import InvoicePatch
from app.api.services.invoices import get_invoice, patch_invoice, serialize_invoice
from app.db.session import SessionLocal


router = APIRouter(dependencies=[Depends(require_api_key)])


@router.get("/invoices/{invoice_id}")
def invoice(invoice_id: UUID) -> dict:
    with SessionLocal() as session:
        result = get_invoice(session, invoice_id)
        if result is None:
            raise HTTPException(status_code=404, detail="Invoice not found")
        return serialize_invoice(*result)


@router.patch("/invoices/{invoice_id}")
async def correct_invoice(invoice_id: UUID, patch: InvoicePatch, request: Request) -> dict:
    body = await request.json()
    field_order = list(body) if isinstance(body, dict) else []
    with SessionLocal() as session:
        try:
            result = patch_invoice(session, invoice_id, patch, field_order)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        if result is None:
            raise HTTPException(status_code=404, detail="Invoice not found")
        session.commit()
        return serialize_invoice(*result)
