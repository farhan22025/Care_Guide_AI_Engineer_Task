from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models import Invoice
from app.validate.validator import ValidationIssueResult


def _normalize_identity(value: str) -> str:
    return "".join(value.casefold().split())


def duplicate_invoice_issue(
    session: Session,
    invoice: Invoice,
) -> ValidationIssueResult | None:
    if not invoice.invoice_number or not invoice.supplier_name or invoice.total is None:
        return None

    number = _normalize_identity(invoice.invoice_number)
    supplier = _normalize_identity(invoice.supplier_name)
    normalized_number = func.lower(
        func.regexp_replace(Invoice.invoice_number, r"[[:space:]]+", "", "g")
    )
    normalized_supplier = func.lower(
        func.regexp_replace(Invoice.supplier_name, r"[[:space:]]+", "", "g")
    )
    candidates = session.scalars(
        select(Invoice).where(
            Invoice.id != invoice.id,
            Invoice.invoice_number.is_not(None),
            Invoice.supplier_name.is_not(None),
            normalized_number == number,
            normalized_supplier == supplier,
        )
    ).all()

    has_duplicate = False
    for candidate in candidates:
        if candidate.total is None:
            continue
        if candidate.total != invoice.total:
            return ValidationIssueResult(
                code="CONFLICT",
                severity="error",
                field="total",
                message="Matching supplier and invoice number have a different total",
            )
        has_duplicate = True

    if has_duplicate:
        return ValidationIssueResult(
            code="DUPLICATE_INVOICE",
            severity="warning",
            field="invoice_number",
            message="Invoice matches an existing supplier and invoice number",
        )
    return None
