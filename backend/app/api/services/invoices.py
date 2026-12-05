from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.api.schemas import InvoicePatch
from app.db.models import (
    Correction,
    Document,
    Invoice,
    LineItem,
    Page,
    ValidationIssue,
)
from app.extract.models import InvoiceData
from app.validate.duplicates import duplicate_invoice_issue
from app.validate.validator import (
    ValidationIssueResult,
    calculate_confidence,
    validate_invoice,
)

GROUNDING_CODES = ("UNGROUNDED_VALUE", "LOW_CONFIDENCE_GROUNDING")


def serialize_invoice(
    invoice: Invoice,
    line_items: list[LineItem],
    issues: list[ValidationIssue],
) -> dict[str, Any]:
    return {
        "id": str(invoice.id),
        "document_id": str(invoice.document_id),
        "page_start": invoice.page_start,
        "page_end": invoice.page_end,
        "invoice_number": invoice.invoice_number,
        "invoice_date": invoice.invoice_date,
        "supplier_name": invoice.supplier_name,
        "customer_name": invoice.customer_name,
        "subtotal": invoice.subtotal,
        "tax": invoice.tax,
        "total": invoice.total,
        "currency": invoice.currency,
        "confidence": invoice.confidence,
        "review_status": invoice.review_status,
        "source": invoice.source,
        "line_items": [
            {
                "id": item.id,
                "description": item.description,
                "quantity": item.quantity,
                "unit_price": item.unit_price,
                "amount": item.amount,
            }
            for item in line_items
        ],
        "validation_issues": [
            {
                "id": issue.id,
                "code": issue.code,
                "severity": issue.severity,
                "field": issue.field,
                "message": issue.message,
            }
            for issue in issues
        ],
    }


def _data_from_invoice(invoice: Invoice) -> InvoiceData:
    return InvoiceData(
        invoice_number=invoice.invoice_number,
        invoice_date=invoice.invoice_date,
        supplier_name=invoice.supplier_name,
        customer_name=invoice.customer_name,
        subtotal=invoice.subtotal,
        tax=invoice.tax,
        total=invoice.total,
        currency=invoice.currency,
    )


def get_invoice(
    session: Session,
    invoice_id: UUID,
) -> tuple[Invoice, list[LineItem], list[ValidationIssue]] | None:
    invoice = session.get(Invoice, invoice_id)
    if invoice is None:
        return None
    line_items = session.scalars(
        select(LineItem).where(LineItem.invoice_id == invoice_id).order_by(LineItem.id)
    ).all()
    issues = session.scalars(
        select(ValidationIssue)
        .where(ValidationIssue.invoice_id == invoice_id)
        .order_by(ValidationIssue.id)
    ).all()
    return invoice, line_items, issues


def patch_invoice(
    session: Session,
    invoice_id: UUID,
    patch: InvoicePatch,
    field_order: list[str] | None = None,
) -> tuple[Invoice, list[LineItem], list[ValidationIssue]] | None:
    invoice = session.scalar(
        select(Invoice).where(Invoice.id == invoice_id).with_for_update()
    )
    if invoice is None:
        return None

    changes = patch.model_dump(exclude_unset=True)
    if field_order:
        changes = {
            field: changes[field]
            for field in field_order
            if field in changes
        }
    if not changes:
        raise ValueError("At least one invoice field is required")
    prior_correction = session.scalar(
        select(Correction)
        .where(Correction.invoice_key == invoice.identity_key)
        .order_by(Correction.id)
        .limit(1)
    )
    invoice_match_number = (
        prior_correction.invoice_match_number
        if prior_correction is not None
        else invoice.invoice_number
    )
    updated_fields: set[str] = set()
    for field, new_value in changes.items():
        old_value = getattr(invoice, field)
        if old_value == new_value:
            continue
        session.add(Correction(
            invoice_id=invoice.id,
            document_id=invoice.document_id,
            invoice_key=invoice.identity_key,
            invoice_match_number=invoice_match_number,
            page_start=invoice.page_start,
            page_end=invoice.page_end,
            field=field,
            old_value=None if old_value is None else str(old_value),
            new_value=None if new_value is None else str(new_value),
        ))
        setattr(invoice, field, new_value)
        updated_fields.add(field)
    if not updated_fields:
        raise ValueError("Invoice values are unchanged")

    existing_grounding = session.scalars(
        select(ValidationIssue).where(
            ValidationIssue.invoice_id == invoice.id,
            ValidationIssue.code.in_(GROUNDING_CODES),
        )
    ).all()
    extraction_issues = [
        {
            "code": issue.code,
            "severity": issue.severity,
            "field": issue.field,
            "message": issue.message,
        }
        for issue in existing_grounding
        if issue.field not in updated_fields
    ]
    session.execute(delete(ValidationIssue).where(ValidationIssue.invoice_id == invoice.id))
    line_items = session.scalars(
        select(LineItem).where(LineItem.invoice_id == invoice.id).order_by(LineItem.id)
    ).all()
    issues = validate_invoice(_data_from_invoice(invoice), line_items, extraction_issues)
    duplicate_issue = duplicate_invoice_issue(session, invoice)
    if duplicate_issue is not None:
        issues.append(duplicate_issue)

    pages = session.scalars(
        select(Page).where(
            Page.document_id == invoice.document_id,
            Page.page_no >= invoice.page_start,
            Page.page_no <= invoice.page_end,
            Page.method == "ocr",
        )
    ).all()
    confidence = calculate_confidence(
        _data_from_invoice(invoice),
        issues,
        [page.ocr_conf for page in pages],
    )
    invoice.confidence = confidence
    has_errors = any(issue.severity == "error" for issue in issues)
    invoice.review_status = "needs_review" if has_errors else "corrected"

    for issue in issues:
        session.add(ValidationIssue(
            invoice_id=invoice.id,
            code=issue.code,
            severity=issue.severity,
            field=issue.field,
            message=issue.message,
        ))

    document = session.get(Document, invoice.document_id)
    if document is not None:
        other_invoices = session.scalars(
            select(Invoice).where(
                Invoice.document_id == document.id,
                Invoice.id != invoice.id,
            )
        ).all()
        if not has_errors and all(item.review_status != "needs_review" for item in other_invoices):
            document.status = "completed"
        elif has_errors:
            document.status = "needs_review"

    session.flush()
    result = get_invoice(session, invoice.id)
    if result is None:
        raise RuntimeError("Invoice disappeared after correction")
    return result
