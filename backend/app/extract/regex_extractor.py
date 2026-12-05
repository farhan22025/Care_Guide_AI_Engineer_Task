import re
from datetime import date
from decimal import Decimal, InvalidOperation

from app.extract.models import InvoiceData


def parse_decimal(value: str) -> Decimal | None:
    token = value.replace(" ", "").replace("O", "0").replace("l", "1").replace("S", "5")
    token = re.sub(r"[^\d,.-]", "", token)
    if not token:
        return None
    if "," in token and "." in token:
        decimal_separator = "," if token.rfind(",") > token.rfind(".") else "."
        thousands_separator = "." if decimal_separator == "," else ","
        token = token.replace(thousands_separator, "")
        if decimal_separator == ",":
            token = token.replace(",", ".")
    elif "," in token:
        if len(token.rsplit(",", 1)[1]) in (1, 2):
            token = token.replace(".", "").replace(",", ".")
        else:
            token = token.replace(",", "")
    elif "." in token:
        if len(token.rsplit(".", 1)[1]) not in (1, 2):
            token = token.replace(".", "")
    try:
        return Decimal(token)
    except InvalidOperation:
        return None


def normalize_source(value: str) -> set[str]:
    normalized = value.replace(" ", "").replace("O", "0").replace("l", "1").replace("S", "5")
    normalized = re.sub(r"[^\d,.-]", "", normalized)
    variants = {normalized}
    parsed = parse_decimal(normalized)
    if parsed is not None:
        variants.update((format(parsed, "f"), format(parsed, ".2f"), str(parsed)))
    return variants


def last_labeled_money(text: str, labels: tuple[str, ...]) -> tuple[Decimal | None, str | None]:
    pattern = re.compile(
        r"(?i)\b(" + "|".join(re.escape(label) for label in labels) + r")\b\s*[:\-]?\s*([^\n\r]+)",
    )
    matches = list(pattern.finditer(text))
    if not matches:
        return None, None
    match = matches[-1]
    line = match.group(2)
    numbers = re.findall(r"[-+]?\s*(?:[$€£¥]\s*)?\d[\d.,]*(?:\s*(?:[$€£¥]))?", line)
    if not numbers:
        return None, line
    return parse_decimal(numbers[-1]), numbers[-1]


def regex_extract(text: str, method: str = "text") -> tuple[InvoiceData, list[dict], list[str]]:
    issues: list[dict] = []
    warnings: list[str] = []

    invoice_match = re.search(
        r"(?im)\b(?:invoice\s*(?:no\.?|number|#)|inv\s*no\.?)\s*[:#-]?\s*([A-Za-z0-9][A-Za-z0-9._/-]*)",
        text,
    )
    invoice_number = invoice_match.group(1).strip() if invoice_match else None
    if invoice_number and not any(char.isdigit() for char in invoice_number):
        invoice_number = None

    date_match = re.search(r"(?i)\b(?:invoice\s*date|date)\b\s*[:\-]?\s*(\d{4}[-/.]\d{1,2}[-/.]\d{1,2}|\d{1,2}[-/.]\d{1,2}[-/.]\d{2,4})", text)
    invoice_date = None
    if date_match:
        raw = re.sub(r"[-/.]", "-", date_match.group(1))
        parts = raw.split("-")
        try:
            if len(parts[0]) == 4:
                parsed = date(int(parts[0]), int(parts[1]), int(parts[2]))
            else:
                first, second, year = (int(part) for part in parts)
                if len(parts[2]) == 2:
                    year += 2000
                parsed = date(year, second, first)
            invoice_date = parsed.isoformat()
        except ValueError:
            invoice_date = None

    supplier_match = re.search(r"(?im)^\s*(?:supplier|vendor|from)\s*[:\-]\s*(.+)$", text)
    supplier_name = supplier_match.group(1).strip() if supplier_match else None
    customer_match = re.search(r"(?im)^\s*(?:customer|client|bill\s*to)\s*[:\-]\s*(.+)$", text)
    customer_name = customer_match.group(1).strip() if customer_match else None

    subtotal, subtotal_text = last_labeled_money(text, ("subtotal", "net"))
    tax, tax_text = last_labeled_money(text, ("tax", "vat", "gst"))
    total, total_text = last_labeled_money(text, ("total", "amount due"))

    currency_match = re.search(r"[$€£¥]", text)
    currency = {"$": "USD", "€": "EUR", "£": "GBP", "¥": "JPY"}.get(currency_match.group(0)) if currency_match else None

    data = InvoiceData(
        invoice_number=invoice_number,
        invoice_date=invoice_date,
        supplier_name=supplier_name,
        customer_name=customer_name,
        subtotal=subtotal,
        tax=tax,
        total=total,
        currency=currency,
    )

    values = (
        ("invoice_number", invoice_number),
        ("subtotal", subtotal_text),
        ("tax", tax_text),
        ("total", total_text),
    )
    updates: dict[str, object] = {}
    for field, value in values:
        if value is None:
            continue
        grounded = value in text or any(normalized in text for normalized in normalize_source(value))
        if not grounded:
            if method == "ocr":
                issues.append({"field": field, "code": "LOW_CONFIDENCE_GROUNDING", "severity": "warning", "message": "Extracted value has low-confidence grounding"})
            else:
                issues.append({"field": field, "code": "UNGROUNDED_VALUE", "severity": "error", "message": "Extracted value is not grounded in source text"})
                updates[field] = None
    if updates:
        data = data.model_copy(update=updates)

    return data, issues, warnings
