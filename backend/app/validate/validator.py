from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Sequence

from app.extract.models import InvoiceData
from app.db.models import LineItem


@dataclass(frozen=True)
class ValidationIssueResult:
    code: str
    severity: str
    field: str | None
    message: str


def _issue(
    code: str,
    field: str | None,
    message: str,
    severity: str = "error",
) -> ValidationIssueResult:
    return ValidationIssueResult(code, severity, field, message)


def validate_invoice(
    data: InvoiceData,
    line_items: Sequence[LineItem] = (),
    extraction_issues: Sequence[dict[str, str]] = (),
    today: date | None = None,
) -> list[ValidationIssueResult]:
    issues = [
        ValidationIssueResult(
            code=issue["code"],
            severity=issue["severity"],
            field=issue.get("field"),
            message=issue["message"],
        )
        for issue in extraction_issues
    ]

    for field in ("invoice_number", "supplier_name", "total"):
        if not getattr(data, field):
            issues.append(_issue("MISSING_FIELD", field, f"{field} is missing"))

    numeric_fields = ("subtotal", "tax", "total")
    valid_values: dict[str, Decimal] = {}
    for field in numeric_fields:
        value = getattr(data, field)
        if value is None:
            continue
        if not isinstance(value, Decimal):
            issues.append(_issue("NON_NUMERIC", field, f"{field} is not numeric"))
            continue
        valid_values[field] = value
        if value < 0:
            issues.append(_issue("NEGATIVE_VALUE", field, f"{field} is negative"))

    for item_index, item in enumerate(line_items):
        for field in ("quantity", "unit_price", "amount"):
            value = getattr(item, field)
            if value is None:
                continue
            issue_field = f"line_items[{item_index}].{field}"
            if not isinstance(value, Decimal):
                issues.append(_issue("NON_NUMERIC", issue_field, f"{issue_field} is not numeric"))
            elif value < 0:
                issues.append(_issue("NEGATIVE_VALUE", issue_field, f"{issue_field} is negative"))

    subtotal = valid_values.get("subtotal")
    tax = valid_values.get("tax")
    total = valid_values.get("total")
    tolerance = Decimal("0.01")
    if subtotal is not None and tax is not None and total is not None:
        if abs(subtotal + tax - total) > tolerance:
            issues.append(_issue("TOTAL_MISMATCH", "total", "Subtotal and tax do not equal total"))

    if line_items and subtotal is not None:
        amounts = [item.amount for item in line_items]
        if all(isinstance(amount, Decimal) for amount in amounts):
            if abs(sum(amounts, Decimal("0")) - subtotal) > tolerance:
                issues.append(
                    _issue("LINE_ITEMS_MISMATCH", "subtotal", "Line item amounts do not equal subtotal")
                )

    for item_index, item in enumerate(line_items):
        quantity, unit_price, amount = item.quantity, item.unit_price, item.amount
        if all(isinstance(value, Decimal) for value in (quantity, unit_price, amount)):
            if abs(quantity * unit_price - amount) > tolerance:
                field = f"line_items[{item_index}].amount"
                issues.append(_issue("LINE_AMOUNT_MISMATCH", field, "Quantity and unit price do not equal amount"))

    if data.invoice_date is not None:
        try:
            parsed_date = date.fromisoformat(data.invoice_date)
            if parsed_date.isoformat() != data.invoice_date:
                raise ValueError
        except ValueError:
            issues.append(_issue("INVALID_DATE", "invoice_date", "Invoice date is not a valid ISO date"))
        else:
            if parsed_date > (today or date.today()):
                issues.append(_issue("FUTURE_DATE", "invoice_date", "Invoice date is in the future"))

    return issues


def calculate_confidence(
    data: InvoiceData,
    issues: Sequence[ValidationIssueResult],
    ocr_confidences: Sequence[Decimal | float | int | None] = (),
) -> Decimal:
    ungrounded_fields = {
        issue.field
        for issue in issues
        if issue.code in ("UNGROUNDED_VALUE", "LOW_CONFIDENCE_GROUNDING")
        and issue.field in ("invoice_number", "subtotal", "tax", "total")
    }
    extracted_fields = {
        field
        for field in ("invoice_number", "subtotal", "tax", "total")
        if getattr(data, field) is not None
    } | ungrounded_fields
    if extracted_fields:
        grounded_count = sum(field not in ungrounded_fields for field in extracted_fields)
        confidence = Decimal(grounded_count) / Decimal(len(extracted_fields))
    else:
        confidence = Decimal("0")

    low_confidence_pages = sum(
        confidence_value is not None and Decimal(str(confidence_value)) < Decimal("70")
        for confidence_value in ocr_confidences
    )
    error_count = sum(issue.severity == "error" for issue in issues)
    confidence -= Decimal("0.1") * (low_confidence_pages + error_count)
    return max(Decimal("0"), confidence)
