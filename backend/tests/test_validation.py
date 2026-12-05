from datetime import date
from decimal import Decimal

import pytest

from app.db.models import LineItem
from app.extract.models import InvoiceData
from app.validate.validator import (
    calculate_confidence,
    validate_invoice,
)


def valid_invoice(**updates: object) -> InvoiceData:
    data = InvoiceData(
        invoice_number="INV-1",
        supplier_name="Acme",
        subtotal=Decimal("10.00"),
        tax=Decimal("1.00"),
        total=Decimal("11.00"),
    )
    return data.model_copy(update=updates)


@pytest.mark.parametrize(
    ("data", "line_items", "extraction_issues", "today", "expected_code"),
    [
        (valid_invoice(supplier_name=None), [], [], date(2026, 1, 1), "MISSING_FIELD"),
        (valid_invoice(total="11.00"), [], [], date(2026, 1, 1), "NON_NUMERIC"),
        (valid_invoice(total=Decimal("-1.00")), [], [], date(2026, 1, 1), "NEGATIVE_VALUE"),
        (valid_invoice(total=Decimal("12.00")), [], [], date(2026, 1, 1), "TOTAL_MISMATCH"),
        (
            valid_invoice(),
            [LineItem(quantity=Decimal("1"), unit_price=Decimal("5"), amount=Decimal("5"))],
            [],
            date(2026, 1, 1),
            "LINE_ITEMS_MISMATCH",
        ),
        (
            valid_invoice(
                subtotal=Decimal("5.00"),
                tax=Decimal("1.00"),
                total=Decimal("6.00"),
            ),
            [LineItem(quantity=Decimal("2"), unit_price=Decimal("3"), amount=Decimal("5"))],
            [],
            date(2026, 1, 1),
            "LINE_AMOUNT_MISMATCH",
        ),
        (valid_invoice(invoice_date="not-a-date"), [], [], date(2026, 1, 1), "INVALID_DATE"),
        (valid_invoice(invoice_date="2026-01-02"), [], [], date(2026, 1, 1), "FUTURE_DATE"),
        (
            valid_invoice(),
            [],
            [{"code": "UNGROUNDED_VALUE", "severity": "error", "field": "total", "message": "Ungrounded"}],
            date(2026, 1, 1),
            "UNGROUNDED_VALUE",
        ),
        (
            valid_invoice(),
            [],
            [{"code": "LOW_CONFIDENCE_GROUNDING", "severity": "warning", "field": "total", "message": "Low confidence"}],
            date(2026, 1, 1),
            "LOW_CONFIDENCE_GROUNDING",
        ),
    ],
)
def test_invoice_validation_rules(
    data: InvoiceData,
    line_items: list[LineItem],
    extraction_issues: list[dict[str, str]],
    today: date,
    expected_code: str,
) -> None:
    issues = validate_invoice(data, line_items, extraction_issues, today)
    assert expected_code in {issue.code for issue in issues}


def test_confidence_accounts_for_grounding_errors_and_weak_ocr() -> None:
    issues = validate_invoice(
        valid_invoice(),
        extraction_issues=[
            {
                "code": "LOW_CONFIDENCE_GROUNDING",
                "severity": "warning",
                "field": "total",
                "message": "Low confidence",
            }
        ],
    )
    confidence = calculate_confidence(valid_invoice(), issues, [Decimal("60")])
    assert confidence == Decimal("0.65")


def test_confidence_floors_at_zero() -> None:
    issues = validate_invoice(
        InvoiceData(),
        extraction_issues=[
            {
                "code": "UNGROUNDED_VALUE",
                "severity": "error",
                "field": "total",
                "message": "Ungrounded",
            }
        ],
    )
    assert calculate_confidence(InvoiceData(), issues, [Decimal("10")]) == Decimal("0")
