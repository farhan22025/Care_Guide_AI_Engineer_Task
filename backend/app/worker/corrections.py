"""Replay append-only invoice corrections after fresh extraction."""

from decimal import Decimal, InvalidOperation
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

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
from app.validate.validator import calculate_confidence, validate_invoice

GROUNDING_CODES = ("UNGROUNDED_VALUE", "LOW_CONFIDENCE_GROUNDING")
DECIMAL_FIELDS = {"subtotal", "tax", "total"}
EDITABLE_FIELDS = {
    "invoice_number",
    "invoice_date",
    "supplier_name",
    "customer_name",
    "subtotal",
    "tax",
    "total",
    "currency",
}


def _normalize_invoice_number(value: str) -> str:
    return "".join(value.casefold().split())


def _field_value(correction: Correction) -> str | Decimal | None:
    if correction.field not in EDITABLE_FIELDS:
        raise ValueError("Unsupported correction field")
    if correction.new_value is None:
        return None
    if correction.field in DECIMAL_FIELDS:
        try:
            return Decimal(correction.new_value)
        except InvalidOperation as exc:
            raise ValueError("Invalid stored decimal correction") from exc
    return correction.new_value


def _find_target(
    invoices: list[Invoice],
    correction: Correction,
) -> Invoice | None:
    if correction.page_start is None or correction.page_end is None:
        return None

    if correction.invoice_match_number is None:
        candidates = [
            invoice
            for invoice in invoices
            if invoice.page_start == correction.page_start
            and invoice.page_end == correction.page_end
        ]
    else:
        expected = _normalize_invoice_number(correction.invoice_match_number)
        candidates = [
            invoice
            for invoice in invoices
            if invoice.invoice_number is not None
            and _normalize_invoice_number(invoice.invoice_number) == expected
        ]
        if len(candidates) > 1:
            candidates = [
                invoice
                for invoice in candidates
                if invoice.page_start == correction.page_start
                and invoice.page_end == correction.page_end
            ]
        if not candidates:
            candidates = [
                invoice
                for invoice in invoices
                if invoice.page_start == correction.page_start
                and invoice.page_end == correction.page_end
            ]
    return candidates[0] if len(candidates) == 1 else None


def _revalidate_invoice(session: Session, invoice: Invoice) -> None:
    line_items = session.scalars(
        select(LineItem)
        .where(LineItem.invoice_id == invoice.id)
        .order_by(LineItem.id)
    ).all()
    existing_issues = session.scalars(
        select(ValidationIssue).where(ValidationIssue.invoice_id == invoice.id)
    ).all()
    updated_fields = {
        correction.field
        for correction in session.scalars(
            select(Correction).where(Correction.invoice_key == invoice.identity_key)
        ).all()
    }
    extraction_issues = [
        {
            "code": issue.code,
            "severity": issue.severity,
            "field": issue.field,
            "message": issue.message,
        }
        for issue in existing_issues
        if issue.code in GROUNDING_CODES and issue.field not in updated_fields
    ]
    session.execute(
        delete(ValidationIssue).where(ValidationIssue.invoice_id == invoice.id)
    )
    data = InvoiceData(
        invoice_number=invoice.invoice_number,
        invoice_date=invoice.invoice_date,
        supplier_name=invoice.supplier_name,
        customer_name=invoice.customer_name,
        subtotal=invoice.subtotal,
        tax=invoice.tax,
        total=invoice.total,
        currency=invoice.currency,
    )
    issues = validate_invoice(data, line_items, extraction_issues)
    duplicate_issue = duplicate_invoice_issue(session, invoice)
    if duplicate_issue is not None:
        issues.append(duplicate_issue)

    page_confidences = session.scalars(
        select(Page.ocr_conf).where(
            Page.document_id == invoice.document_id,
            Page.page_no >= invoice.page_start,
            Page.page_no <= invoice.page_end,
            Page.method == "ocr",
        )
    ).all()
    invoice.confidence = calculate_confidence(data, issues, page_confidences)
    has_errors = any(issue.severity == "error" for issue in issues)
    invoice.review_status = "needs_review" if has_errors else "corrected"
    session.add_all(
        ValidationIssue(
            invoice_id=invoice.id,
            code=issue.code,
            severity=issue.severity,
            field=issue.field,
            message=issue.message,
        )
        for issue in issues
    )


def replay_document_corrections(
    session: Session,
    document_id: UUID,
) -> tuple[int, bool]:
    corrections = session.scalars(
        select(Correction)
        .where(Correction.document_id == document_id)
        .order_by(Correction.id)
    ).all()
    if not corrections:
        return 0, False

    grouped: dict[UUID, list[Correction]] = {}
    manual_review = False
    for correction in corrections:
        if correction.invoice_key is None:
            manual_review = True
            continue
        grouped.setdefault(correction.invoice_key, []).append(correction)

    invoices = session.scalars(
        select(Invoice)
        .where(Invoice.document_id == document_id)
        .order_by(Invoice.page_start, Invoice.id)
    ).all()
    used_invoice_ids: set[UUID] = set()
    applied_count = 0

    for invoice_key, entries in grouped.items():
        anchor = entries[0]
        if any(
            entry.invoice_match_number != anchor.invoice_match_number
            or entry.page_start != anchor.page_start
            or entry.page_end != anchor.page_end
            for entry in entries
        ):
            manual_review = True
            continue

        target = _find_target(invoices, anchor)
        if target is None or target.id in used_invoice_ids:
            manual_review = True
            continue

        try:
            changes = [(entry.field, _field_value(entry)) for entry in entries]
        except ValueError:
            manual_review = True
            continue

        target.identity_key = invoice_key
        if target.invoice_number is None and anchor.invoice_match_number is not None:
            target.invoice_number = anchor.invoice_match_number
        for field, value in changes:
            setattr(target, field, value)
        for entry in entries:
            entry.invoice_id = target.id
        used_invoice_ids.add(target.id)
        applied_count += len(changes)
        _revalidate_invoice(session, target)

    document = session.get(Document, document_id)
    if document is not None:
        invoice_statuses = session.scalars(
            select(Invoice.review_status).where(Invoice.document_id == document_id)
        ).all()
        document.status = (
            "needs_review"
            if manual_review or any(value == "needs_review" for value in invoice_statuses)
            else "completed"
        )

    return applied_count, manual_review
