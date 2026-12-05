from decimal import Decimal

from app.extract.regex_extractor import regex_extract
from app.readers.base import PageData
from app.segment.segmenter import segment_pages


def test_invoice_date_not_mistaken_as_invoice_number() -> None:
    data, _issues, _warnings = regex_extract("Invoice Date: 2026-01-01\nSupplier: Acme\nTotal: 100")
    assert data.invoice_number is None


def test_subtotal_before_total() -> None:
    data, _issues, _warnings = regex_extract(
        "Subtotal: 80.00\nTax: 20.00\nTotal: 100.00"
    )
    assert data.subtotal == Decimal("80.00")
    assert data.total == Decimal("100.00")


def test_european_number_format() -> None:
    data, _issues, _warnings = regex_extract(
        "Invoice Number: INV-1\nTotal: 1.250,50"
    )
    assert data.total == Decimal("1250.50")


def test_segments_multiple_invoices_across_pages() -> None:
    pages = [
        PageData(index, f"Invoice Number: INV-{index//10 + 1}\ncontinued text", "text")
        for index in range(1, 101)
    ]
    segments = segment_pages(pages)
    assert len(segments) == 11
