import uuid
from decimal import Decimal

import pytest

from app.db.models import Document, Invoice
from app.db.session import SessionLocal
from app.validate.duplicates import duplicate_invoice_issue


@pytest.mark.parametrize(
    ("second_total", "expected_code", "expected_severity"),
    [
        (Decimal("100.00"), "DUPLICATE_INVOICE", "warning"),
        (Decimal("101.00"), "CONFLICT", "error"),
    ],
)
def test_duplicate_invoice_and_conflict_detection(
    second_total: Decimal,
    expected_code: str,
    expected_severity: str,
) -> None:
    with SessionLocal() as session:
        document = Document(
            sha256=uuid.uuid4().hex,
            filename="duplicate.pdf",
            mime="application/pdf",
            size_bytes=100,
            status="processing",
            pages_done=1,
        )
        session.add(document)
        session.flush()

        existing = Invoice(
            document_id=document.id,
            page_start=1,
            page_end=1,
            invoice_number="INV 1",
            supplier_name="Acme Inc",
            total=Decimal("100.00"),
            confidence=Decimal("1"),
            review_status="ok",
            source="pdf",
            raw_json={},
        )
        current = Invoice(
            document_id=document.id,
            page_start=2,
            page_end=2,
            invoice_number=" inv1 ",
            supplier_name="ACME\tInc",
            total=second_total,
            confidence=Decimal("1"),
            review_status="ok",
            source="pdf",
            raw_json={},
        )
        session.add_all((existing, current))
        session.flush()

        issue = duplicate_invoice_issue(session, current)

        assert issue is not None
        assert issue.code == expected_code
        assert issue.severity == expected_severity
