from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query

from app.api.dependencies import require_api_key
from app.db.session import SessionLocal
from app.search.service import search_chunks


router = APIRouter(dependencies=[Depends(require_api_key)])


@router.get("/search")
def search(
    q: str = Query(min_length=1, max_length=512),
    mode: Literal["keyword", "semantic"] = "keyword",
    supplier: str | None = None,
    status: str | None = None,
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
        return search_chunks(
            session,
            q,
            mode,
            supplier,
            status,
            created_from,
            created_to,
            invoice_date_from,
            invoice_date_to,
            limit,
            offset,
        )
