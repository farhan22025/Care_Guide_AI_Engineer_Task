from pathlib import Path

import pandas as pd
from reportlab.pdfgen import canvas

from app.readers import reader_for
from app.readers.base import UnreadableDocument


def test_digital_pdf_reader(tmp_path: Path) -> None:
    path = tmp_path / "digital.pdf"
    pdf = canvas.Canvas(str(path))
    pdf.drawString(72, 720, "Invoice Number: INV-2026-001")
    pdf.drawString(72, 700, "Total: 125.50")
    pdf.save()

    pages = list(reader_for(str(path), "application/pdf").read())

    assert len(pages) == 1
    assert pages[0].method == "text"
    assert "INV-2026-001" in pages[0].text


def test_csv_reader_skips_blank_and_total_rows(tmp_path: Path) -> None:
    path = tmp_path / "ledger.csv"
    path.write_text(
        "invoice_no,supplier,total\nINV-1,Acme,100.00\n,\nGrand Total,,100.00\n",
        encoding="utf-8",
    )

    pages = list(reader_for(str(path), "text/csv").read())

    assert len(pages) == 1
    assert "INV-1" in pages[0].text


def test_multi_sheet_xlsx_reader(tmp_path: Path) -> None:
    path = tmp_path / "ledger.xlsx"
    with pd.ExcelWriter(path) as writer:
        pd.DataFrame({"invoice_no": ["INV-1"], "supplier": ["Acme"], "total": [100]}).to_excel(
            writer, sheet_name="First", index=False
        )
        pd.DataFrame({"invoice_no": ["INV-2"], "supplier": ["Beta"], "total": [200]}).to_excel(
            writer, sheet_name="Second", index=False
        )

    pages = list(reader_for(str(path), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet").read())

    assert len(pages) == 2
    assert "INV-1" in pages[0].text
    assert "INV-2" in pages[1].text


def test_corrupt_pdf_reader(tmp_path: Path) -> None:
    path = tmp_path / "corrupt.pdf"
    path.write_bytes(b"not a pdf")

    try:
        list(reader_for(str(path), "application/pdf").read())
        raise AssertionError("corrupt PDF should fail")
    except UnreadableDocument:
        pass
